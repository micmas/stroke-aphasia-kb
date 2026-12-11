#!/usr/bin/env python3
"""Resumable OA source collection for Stroke KB; never changes eligibility or extraction.

Only explicitly licensed, identifier-matched copies are saved to each chapter's
private R2 prefix. Exclusions remove those copies, retaining source/checksum history.
"""
from __future__ import annotations
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
import datetime as dt
import hashlib
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import fcntl
import time
import unicodedata
import urllib.error
import urllib.parse as U
import urllib.request as H
import xml.etree.ElementTree as ET
import uuid
import zipfile
import yaml

ROOT = Path(__file__).resolve().parents[1]
PREFIX = 'open-access/'
BUCKETS = {'aphasia':'stroke-aphasia-kb-pdfs','dysphagia':'dysphagia-kb-private','practice':'stroke-kb-practice-private'}
MAX_PDF = 60 * 1024 * 1024
EMAIL = 'm.massontrottier@uq.edu.au'
S3 = 'https://pmc-oa-opendata.s3.amazonaws.com/'
ID = re.compile(r'^(?:C\d+|U[a-f0-9]{32}|(?:DYS|PLE)-[a-f0-9]{16})$')

def now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='microseconds')

def doi(value):
    return re.sub(r'^https?://(?:dx\.)?doi.org/|^doi:\s*', '', str(value or ''), flags=re.I).strip().lower()

def licence(value):
    value = str(value or '').lower().replace('_','-').replace(' ','-')
    value=re.sub(r'^https?://creativecommons.org/(?:licenses|publicdomain)/','',value).rstrip('/')
    match = re.fullmatch(r'(cc0|cc-by(?:-nc)?(?:-sa|-nd)?|by(?:-nc)?(?:-sa|-nd)?|zero)(?:[/\-][1-4]\.0)?', value)
    if not match: return None
    code = match[1]
    return 'cc0' if code in ('zero','cc0') else code if code.startswith('cc-') else 'cc-'+code

def safe_url(url):
    p = U.urlsplit(url)
    if p.scheme != 'https' or not p.hostname or p.username or p.password or p.port not in (None,443):
        raise ValueError('Unsafe download address')
    for item in socket.getaddrinfo(p.hostname,443,type=socket.SOCK_STREAM):
        if not ipaddress.ip_address(item[4][0]).is_global: raise ValueError('Non-public download address')
    return url

class Redirects(H.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        safe_url(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def public_get(url, limit=8*1024*1024):
    safe_url(url)
    request=H.Request(url,headers={'User-Agent':f'Stroke-KB/1.0 (mailto:{EMAIL})','Accept':'application/json, application/pdf, */*'})
    with H.build_opener(Redirects()).open(request,timeout=35) as response:
        if int(response.headers.get('Content-Length') or 0)>limit: raise ValueError('File exceeds size limit')
        content=response.read(limit+1)
        if len(content)>limit: raise ValueError('File exceeds size limit')
        return content,response.geturl()

def get_json(url):
    return json.loads(public_get(url)[0])

def normal_text(value):
    text=re.sub(r'<[^>]+>','',str(value or '')).casefold().translate(str.maketrans({'ø':'o','ł':'l','đ':'d'}))
    text=unicodedata.normalize('NFKC',text)
    if any(c.isalpha() and 'LATIN' not in unicodedata.name(c,'') for c in text):
        return ''.join(c for c in text if c.isalnum() or unicodedata.category(c).startswith('M'))
    return ''.join(c for c in unicodedata.normalize('NFKD',text) if c.isalnum())

EPMC = 'https://www.ebi.ac.uk/europepmc/webservices/rest/'
OPENALEX = 'https://api.openalex.org/works'


def first_family(record):
    authors=record.get('authors') or []
    author=next(iter(authors),'') if isinstance(authors,list) else str(authors).split(';')[0]
    if isinstance(author,dict):
        return author.get('family') or author.get('lastName') or ''
    name=str(record.get('first_author') or author or '')
    # Imported PubMed names use "family, given" or "family INITIALS".
    return re.sub(r'\s+[A-Z](?:\.?[A-Z])*\.?$','',name.split(',')[0]).strip()


def pmid(value):
    value=str(value or '').removeprefix('https://pubmed.ncbi.nlm.nih.gov/').rstrip('/')
    return value if re.fullmatch(r'[0-9]+',value) else ''


def openalex_url(path='', **query):
    if os.getenv('OPENALEX_API_KEY'): query['api_key']=os.environ['OPENALEX_API_KEY']
    return OPENALEX+path+('?' + U.urlencode(query) if query else '')


def openalex_json(url):
    try: return get_json(url)
    except urllib.error.HTTPError as exc:
        if not os.getenv('OPENALEX_API_KEY') and exc.code in (401,403,429): return {}
        raise


def identify(record):
    """Accept a complete, unambiguous exact title/year/first-author result."""
    if record.get('doi') or record.get('pmid'): return record
    title=record.get('title') or ''
    year=str(record.get('year') or '')
    family=first_family(record)
    if len(normal_text(title))<20 or not re.fullmatch(r'\d{4}',year) or not normal_text(family):
        return record
    words=' '.join(re.findall(r'\w+',title))[:400]
    urls=[
        ('Europe PMC',EPMC+'search?'+U.urlencode({'query':f'TITLE:"{words}" AND FIRST_PDATE:[{year}-01-01 TO {year}-12-31]',
                                                  'format':'json','pageSize':25,'resultType':'core'})),
        ('Crossref','https://api.crossref.org/works?'+U.urlencode({'query.bibliographic':words,'query.author':family,'rows':25,
                   'filter':f'from-pub-date:{year}-01-01,until-pub-date:{year}-12-31','mailto':EMAIL})),
        ('OpenAlex',openalex_url(filter=f'title.search:{words},publication_year:{year}',per_page=25)),
    ]
    failures=[]
    for provider,url in urls:
        try: data=openalex_json(url) if provider=='OpenAlex' else get_json(url)
        except (urllib.error.URLError,TimeoutError,ConnectionError) as exc:
            if temporary(exc): failures.append(exc)
            continue
        if provider=='Europe PMC':
            rows=data.get('resultList',{}).get('result',[])
            total=data.get('hitCount',len(rows))
        elif provider=='Crossref':
            message=data.get('message',{})
            rows=message.get('items',[])
            total=message.get('total-results',len(rows))
        else:
            rows=data.get('results',[])
            total=data.get('meta',{}).get('count',len(rows))
        if provider!='Crossref' and int(total)>len(rows): continue
        matches=[]
        for row in rows:
            if provider=='Europe PMC':
                if row.get('source')!='MED': continue
                pub_types=(row.get('pubTypeList') or {}).get('pubType') or []
                if isinstance(pub_types,str): pub_types=[pub_types]
                types=[normal_text(t) for t in [row.get('pubType'),*pub_types]]
                if any('abstract' in t and any(tag in t for tag in ('conference','meeting','congress')) for t in types):
                    continue
                author=(row.get('authorList',{}).get('author') or [{}])[0]
                name=author.get('lastName') or first_family({'first_author':row.get('authorString','').split(',')[0]})
                t,y=row.get('title'),row.get('pubYear')
                d,p=row.get('doi'),row.get('id')
            elif provider=='Crossref':
                if row.get('type')!='journal-article': continue
                name=(row.get('author') or [{}])[0].get('family')
                date=row.get('published') or row.get('issued') or {}
                y=(date.get('date-parts') or [[None]])[0][0]
                t=(row.get('title') or [''])[0]
                d,p=row.get('DOI'),None
            else:
                authorship=(row.get('authorships') or [{}])[0]
                name=authorship.get('raw_author_name') or authorship.get('author',{}).get('display_name','')
                if ',' in name: name=name.split(',')[0]
                elif name.casefold().endswith(' '+family.casefold()):
                    given=name[:-len(family)].strip()
                    # With an unstructured provider name, extra words can be
                    # part of the surname. Accept them only with a full-name match.
                    authors=record.get('authors') or []
                    first=authors[0] if isinstance(authors,list) and authors else ''
                    if len(given.split())==1 or (isinstance(first,str) and normal_text(first) in
                            (normal_text(name),normal_text(family+given))): name=family
                t,y=row.get('title'),row.get('publication_year')
                ids=row.get('ids') or {}
                d,p=row.get('doi') or ids.get('doi'),ids.get('pmid')
            if normal_text(t)==normal_text(title) and str(y)==year and normal_text(name)==normal_text(family):
                matches.append((doi(d),pmid(p)))
        if len(matches)>1: return record
        if matches and any(matches[0]):
            d,p=matches[0]
            return dict(record,doi=d,pmid=p,identifier_match={'provider':provider,
                        'method':'exact title, year and first author','url':url.split('&api_key=')[0]})
    if failures: raise failures[0]
    return record


class PreconditionFailed(RuntimeError):
    """Another writer changed this object since it was read."""


def match_header(etag):
    return {'If-Match': '"'+etag.strip('"')+'"'} if etag is not None else {'If-None-Match':'*'}


class R2:
    def __init__(self, bucket):
        self.bucket=bucket
        self.base=f"https://api.cloudflare.com/client/v4/accounts/{os.environ['CLOUDFLARE_ACCOUNT_ID']}/r2/buckets/{bucket}/objects"
        self.token=os.environ.get('CLOUDFLARE_API_TOKEN')
        self.wrangler=os.environ.get('STROKE_KB_WRANGLER')
        self.token_checked=0
        self.conditional_writes=False
        self.conditional_delete=False
        self.s3=None
    def auth_token(self,force=False):
        if self.wrangler and (force or time.monotonic()-self.token_checked>30):
            # Concurrent collections share one Wrangler sign-in. Serialize its
            # refresh so a rotated OAuth refresh token is never reused in parallel.
            lock=Path(tempfile.gettempdir())/f'stroke-kb-auth-{os.getuid()}.lock'
            with lock.open('a') as handle:
                fcntl.flock(handle,fcntl.LOCK_EX)
                result=subprocess.run([self.wrangler,'auth','token','--json'],capture_output=True,text=True,timeout=60)
            try: token=json.loads(result.stdout).get('token') if result.returncode==0 else None
            except ValueError: token=None
            if not token: raise RuntimeError('Cloudflare sign-in unavailable. Run wrangler login, then resume.')
            self.token=token; self.token_checked=time.monotonic()
        if not self.token: raise RuntimeError('Set CLOUDFLARE_API_TOKEN or use --wrangler with your signed-in Wrangler installation')
        return self.token
    def call(self, method, key='', data=None, query=None, content_type='application/json', *, headers=None, with_etag=False):
        if self.s3 and method in ('GET','PUT') and (headers or with_etag):
            return self.s3_object(method,key,data,content_type,headers or {},with_etag)
        url=self.base+('/'+U.quote(key,safe='/') if key else '')+('?' + U.urlencode(query) if query else '')
        for attempt in range(4):
            try:
                req=H.Request(url,data=data,method=method,headers={'Authorization':'Bearer '+self.auth_token(),'Content-Type':content_type, **(headers or {})})
                with H.urlopen(req,timeout=90) as res:
                    raw=res.read()
                    if not with_etag: return raw
                    etag=res.headers.get('ETag')
                    if not etag: raise RuntimeError('R2 object is missing its ETag')
                    return raw,etag
            except urllib.error.HTTPError as e:
                if e.code==412: raise PreconditionFailed(key) from e
                if e.code==404 and method in ('GET','DELETE'): return (None,None) if with_etag else None
                if e.code==401 and self.wrangler and attempt<3:
                    self.auth_token(force=True)
                    continue
                if e.code not in (429,500,502,503,504) or attempt==3: raise RuntimeError(f'R2 {method} failed: HTTP {e.code}') from None
                time.sleep(2**attempt*2)
            except (TimeoutError,ConnectionError,urllib.error.URLError):
                if attempt==3:raise RuntimeError(f'R2 {method} failed after repeated network interruptions') from None
                time.sleep(2**attempt*2)
        raise RuntimeError('R2 unavailable')
    def get(self,key,default=None):
        raw=self.call('GET',key)
        return json.loads(raw) if raw is not None else default
    def s3_object(self,method,key,data,content_type,headers,with_etag):
        from botocore.exceptions import ClientError
        args={'Bucket':self.bucket,'Key':key}
        try:
            if method=='GET':
                res=self.s3.get_object(**args)
                with res['Body'] as body: raw=body.read()
                return (raw,res['ETag']) if with_etag else raw
            if 'If-Match' in headers: args['IfMatch']=headers['If-Match']
            if 'If-None-Match' in headers: args['IfNoneMatch']=headers['If-None-Match']
            self.s3.put_object(**args,Body=data,ContentType=content_type)
        except ClientError as exc:
            code=exc.response['ResponseMetadata']['HTTPStatusCode']
            if code==412: raise PreconditionFailed(key) from exc
            if code==404 and method=='GET': return (None,None) if with_etag else None
            raise
    def verify_conditions(self):
        # The bearer management endpoint accepts stale writes. It cannot be used
        # for CAS, and monthly REST-only runs must not write even a probe key.
        if not (os.environ.get('R2_ACCESS_KEY_ID') and os.environ.get('R2_SECRET_ACCESS_KEY')):
            return False
        import boto3
        self.s3=boto3.client('s3',region_name='auto',
            endpoint_url=f"https://{os.environ['CLOUDFLARE_ACCOUNT_ID']}.r2.cloudflarestorage.com",
            aws_access_key_id=os.environ['R2_ACCESS_KEY_ID'],aws_secret_access_key=os.environ['R2_SECRET_ACCESS_KEY'])
        key=f'{PREFIX}conditions/{uuid.uuid4().hex}.json'
        self.put_if_match(key,{},None)
        try:
            value,etag=self.get_with_etag(key)
            if value!={} or not etag: raise RuntimeError('R2 conditional read probe failed')
            self.put_if_match(key,{'updated':True},etag)
            for stale in (None,etag):
                try: self.put_if_match(key,{},stale)
                except PreconditionFailed: continue
                raise RuntimeError('R2 S3 ignored a conditional PUT')
            return True
        finally: self.delete(key)
    def get_with_etag(self,key,default=None):
        raw,etag=self.call('GET',key,with_etag=True)
        return (json.loads(raw) if raw is not None else default),etag
    def put_if_match(self,key,value,etag):
        self.call('PUT',key,json.dumps(value,ensure_ascii=False).encode(),headers=match_header(etag))
    def delete_if_match(self,key,etag):
        if self.conditional_delete: self.call('DELETE',key,headers=match_header(etag))
    def exists(self,key):
        return any(name==key for name in self.keys(key,1))
    def put(self,key,value):
        self.call('PUT',key,json.dumps(value,ensure_ascii=False).encode())
    def delete(self,key): self.call('DELETE',key)
    def entries(self,prefix,limit=None):
        cursor=None
        while True:
            q={'prefix':prefix,'per_page':min(limit or 1000,1000)}
            if cursor: q['cursor']=cursor
            data=json.loads(self.call('GET',query=q))
            if not data.get('success'): raise RuntimeError('R2 listing failed')
            yield from data['result']
            info=data.get('result_info',{})
            if limit or not info.get('is_truncated'): break
            cursor=info['cursor']
    def keys(self,prefix,limit=None):
        return (item['key'] for item in self.entries(prefix,limit))
    def decision(self,item):
        metadata=item.get('custom_metadata')
        return metadata if isinstance(metadata,dict) and 'decision' in metadata else self.get(item['key'])
    def blocked(self,id):
        return any(self.decision(item).get('decision')=='exclude'
                   for item in self.entries(f'{PREFIX}decisions/{id}/'))

def require_ready(chapter,store):
    ready=store.get(PREFIX+'decisions-ready.json')
    if not isinstance(ready,dict) or not ready.get('at') or (chapter=='dysphagia' and ready.get('version')!=2):
        raise RuntimeError(f'{chapter.title()} decision reconciliation must finish before collecting PDFs')


def same_paper(a,b):
    pairs=[(doi(a.get('doi')),doi(b.get('doi'))),(str(a.get('pmid') or ''),str(b.get('pmid') or ''))]
    shared=[x==y for x,y in pairs if x and y]
    if shared: return all(shared)
    if a==b: return True
    left_title=' '.join(str(a.get('title') or '').casefold().split())
    right_title=' '.join(str(b.get('title') or '').casefold().split())
    title=normal_text(left_title)
    title_matches=(title and title==normal_text(right_title)) or (left_title and left_title==right_title)
    year=(str(a.get('year') or ''),str(b.get('year') or ''))
    family=(normal_text(first_family(a)),normal_text(first_family(b)))
    if any(x or y for x,y in pairs):
        if title_matches and all(year) and year[0]==year[1] and all(family) and family[0]==family[1]: return True
    elif title_matches and all(not x or not y or x==y for x,y in (year,family)): return True
    # Some older discoveries name only a file. A shared export filename alone
    # cannot corroborate a different or missing record number.
    def discoveries(record):
        keys=set()
        for source in record.get('sources') or []:
            if not isinstance(source,dict) or not source.get('search'): continue
            for field in ('record','file'):
                value=source.get(field)
                if value is not None and str(value).strip():
                    keys.add((str(source['search']),field,str(value)))
                    break
        return keys
    return bool(discoveries(a) & discoveries(b))


def candidates(chapter,store,extra=()):
    if chapter!='aphasia':
        require_ready(chapter,store)
        manifest=store.get('screening/records.json')
        if not manifest: raise RuntimeError(f'Missing {chapter.title()} import')
        by_id={}
        for path in ['screening/'+chunk for chunk in manifest['chunks']]+['monthly/records.json']:
            rows=store.get(path,[] if path.startswith('monthly/') else None)
            if not isinstance(rows,list): raise ValueError(f'Invalid {chapter} register {path}')
            for row in rows:
                old=by_id.setdefault(row['id'],row)
                if old is not row and not same_paper(old,row):
                    old['reconciliation_error']=f"Conflicting papers for {row['id']}"
        return list(by_id.values())

    data=yaml.load((ROOT/'screening/candidates.yaml').read_text(),Loader=getattr(yaml,'CSafeLoader',yaml.SafeLoader))
    rows=data if isinstance(data,list) else data['candidates']
    by_id={r['id']:r for r in rows}
    monthly=ROOT/'screening/monthly-candidates.json'
    if monthly.exists():
        for row in json.loads(monthly.read_text()): by_id.setdefault(row['id'],row)
    for row in extra:
        old=by_id.setdefault(row['id'],dict(row))
        if not same_paper(old,row): old['reconciliation_error']=f"Conflicting papers for {row['id']}"
    events=[]
    for path in sorted((ROOT/'logs/portal/inbox').glob('*_screen_*.json')):
        event=json.loads(path.read_text())
        if event.get('id') in by_id and not event.get('role'):
            submitted=event.get('submitted') or event.get('date') or path.name.split('_')[0].split('-')[0]
            events.append((timestamp(submitted),path.name,event))
    pending={}
    for stamp,_,event in sorted(events):
        pending.setdefault(event['id'],[]).append((stamp,event))
    for id,inbox in pending.items():
        row=by_id[id]
        history=[]
        for decision in row.get('screening',[]):
            receipt=str(decision.get('record') or '').split('_')[0].split('-')[0]
            stamp=timestamp(decision.get('submitted')) or timestamp(receipt) or timestamp(decision.get('date'))
            history.append((stamp,decision))
        row['screening']=[d for _,d in sorted(history+inbox,key=lambda entry:entry[0])]
    for row in by_id.values():
        latest={d['stage']:d for d in row.get('screening',[]) if not d.get('role') and d.get('stage') in ('title_abstract','full_text')}
        row['excluded']=bool(row.get('duplicate_of') or any(d.get('decision')=='exclude' for d in latest.values()))
        row['kept']=not row['excluded'] and any(d.get('decision')=='include' for d in latest.values())
    return list(by_id.values())


def pmc_locations(record):
    identifier=str(record.get('pmid') or doi(record.get('doi')))
    if not identifier: return []
    q=U.urlencode({'ids':identifier,'format':'json','tool':'stroke-kb','email':EMAIL})
    mapped=get_json('https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/?'+q).get('records',[])
    pmc=next((r for r in mapped if r.get('pmcid') and str(r.get('requested-id','')).lower()==identifier.lower()),None)
    if not pmc or pmc.get('live') is False or pmc.get('live')=='false': return []
    pmcid=pmc['pmcid']
    if not re.fullmatch(r'PMC\d+',pmcid): return []
    xml=ET.fromstring(public_get(S3+'?'+U.urlencode({'list-type':2,'prefix':pmcid+'.','delimiter':'/'}))[0])
    prefixes=[x.text for x in xml.findall('{*}CommonPrefixes/{*}Prefix')]
    out=[]
    for prefix in prefixes[:10]:
        version=prefix.rstrip('/')
        if not re.fullmatch(re.escape(pmcid)+r'\.\d+',version): continue
        metadata=get_json(S3+version+'/'+version+'.json')
        if doi(record.get('doi')) and doi(metadata.get('doi'))!=doi(record['doi']): continue
        if record.get('pmid') and str(metadata.get('pmid'))!=str(record['pmid']): continue
        code=licence(metadata.get('license_code'))
        if not code or not metadata.get('pdf_url'): continue
        url=metadata['pdf_url']
        if url.startswith('s3://pmc-oa-opendata/'): url=S3+url.removeprefix('s3://pmc-oa-opendata/')
        if U.urlsplit(url).hostname!='pmc-oa-opendata.s3.amazonaws.com': continue
        out.append({'url':url,'licence':code,'licence_text':metadata.get('license_code'),'provider':'PMC','pmcid':pmcid,
                    'version':'acceptedVersion' if str(metadata.get('is_manuscript')).lower() in ('yes','true') else 'publishedVersion',
                    'metadata_url':S3+version+'/'+version+'.json'})
    return sorted(out,key=lambda x:x['version']!='publishedVersion')

def unpaywall_locations(record):
    identifier=doi(record.get('doi'))
    if not identifier: return []
    url='https://api.unpaywall.org/v2/'+U.quote(identifier,safe='')+'?'+U.urlencode({'email':EMAIL})
    try: data=get_json(url)
    except urllib.error.HTTPError as exc:
        if exc.code==404: return []
        raise
    if doi(data.get('doi'))!=identifier or not data.get('is_oa'): return []
    locations=data.get('oa_locations') or []
    licensed=[{'url':loc['url_for_pdf'],'licence':licence(loc['license']),'licence_text':loc['license'],'provider':'Unpaywall',
             'version':loc.get('version'),'metadata_url':'https://api.unpaywall.org/v2/'+U.quote(identifier,safe='')}
            for loc in locations if loc.get('url_for_pdf') and licence(loc.get('license'))
            and not (U.urlsplit(loc['url_for_pdf']).hostname or '').endswith('ncbi.nlm.nih.gov')]
    if licensed and record.get('pmid'):
        # Unpaywall only identifies the DOI. Corroborate a supplied PMID before
        # accepting this location, even when the paper has no PMC deposit.
        _,rows=europe_pmc_hits(record)
        if not any(identifiers_match(record,row.get('doi'),europe_pmc_pmid(row)) for row in rows): return []
    return licensed

def identifiers_match(record,returned_doi,returned_pmid):
    return ((not record.get('doi') or doi(record['doi'])==doi(returned_doi))
            and (not record.get('pmid') or str(record['pmid'])==pmid(returned_pmid)))


def jats_licence(pmcid,record):
    root=ET.fromstring(public_get(EPMC+pmcid+'/fullTextXML')[0])
    if root.tag.split('}')[-1]!='article': return None
    meta=root.find('./{*}front/{*}article-meta')
    if meta is None: return None
    for node in meta.findall('{*}article-id'):
        typ=node.get('pub-id-type')
        value=(node.text or '').strip()
        if typ in ('pmcid','pmc') and value.removeprefix('PMC')!=pmcid[3:]: return None
        if typ=='doi' and record.get('doi') and doi(value)!=doi(record['doi']): return None
        if typ=='pmid' and record.get('pmid') and value!=str(record['pmid']): return None
    for node in meta.findall('{*}permissions/{*}license'):
        href=node.get('{http://www.w3.org/1999/xlink}href')
        if licence(href): return href
        ref_tags={node.tag.removesuffix('license')+'license_ref','license_ref',
                  '{http://www.niso.org/schemas/ali/1.0/}license_ref',
                  '{http://www.niso.org/schemas/ali/1.0}license_ref'}
        for ref in node:
            if ref.tag not in ref_tags or len(ref): continue
            raw=(ref.text or '').strip()
            if licence(raw): return raw
    return None


def europe_pmc_pmid(row):
    return row.get('pmid') or (row.get('id') if row.get('source')=='MED' else '')


def europe_pmc_hits(record):
    identifier=doi(record.get('doi'))
    p=pmid(record.get('pmid'))
    if not identifier and not p: return '',[]
    query=f'EXT_ID:{p} AND SRC:MED' if p else f'DOI:"{identifier}"'
    url=EPMC+'search?'+U.urlencode({'query':query,'resultType':'core','format':'json'})
    return url,get_json(url).get('resultList',{}).get('result',[])


def europe_pmc_locations(record):
    url,results=europe_pmc_hits(record)
    out=[]
    for row in results:
        pmcid=row.get('pmcid') or ''
        if (not re.fullmatch(r'PMC[1-9]\d*',pmcid) or row.get('isOpenAccess')!='Y' or row.get('hasPDF')!='Y'
            or not identifiers_match(record,row.get('doi'),europe_pmc_pmid(row))):
            continue
        raw=row.get('license') or row.get('licence') or jats_licence(pmcid,record)
        if not licence(raw): continue
        batch=(int(pmcid[3:])+9999)//10000
        archive=f'https://ftp.ebi.ac.uk/pub/databases/pmc/pdf/OA/PMCxxxx{batch:03d}/{pmcid}.zip'
        out.append(dict(url=archive,pmcid=pmcid,provider='Europe PMC',licence=licence(raw),licence_text=raw,
                        version='acceptedVersion' if row.get('authMan')=='Y' else '',metadata_url=url))
    return out


def openalex_locations(record):
    d,p=doi(record.get('doi')),pmid(record.get('pmid'))
    if not d and not p: return []
    path='/doi:'+U.quote(d,safe='/') if d else '/pmid:'+p
    data=openalex_json(openalex_url(path))
    ids=data.get('ids') or {}
    if not identifiers_match(record,data.get('doi') or ids.get('doi'),ids.get('pmid')) or (data.get('open_access') or {}).get('is_oa') is not True:
        return []
    out=[];seen=set()
    for loc in [data.get('best_oa_location'),*(data.get('locations') or [])]:
        if not loc or loc.get('is_oa') is not True: continue
        raw=loc.get('license')
        url=loc.get('pdf_url') or ''
        if not licence(raw) or not url.startswith('https://') or url in seen: continue
        seen.add(url)
        out.append(dict(provider='OpenAlex',url=url,licence=licence(raw),licence_text=raw,
                        version=loc.get('version'),metadata_url=OPENALEX+path))
    return out


def archive_pdf(content,pmcid):
    if len(content)>MAX_PDF: raise ValueError('Archive exceeds size limit')
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        entries=[entry for entry in archive.infolist() if entry.filename==pmcid+'.pdf']
        if len(entries)!=1: raise ValueError('Missing or ambiguous article PDF')
        entry=entries[0]
        if entry.file_size>MAX_PDF or entry.compress_size>MAX_PDF: raise ValueError('PDF exceeds size limit')
        with archive.open(entry) as stream: pdf=stream.read(MAX_PDF+1)
        if len(pdf)>MAX_PDF or len(pdf)!=entry.file_size: raise ValueError('Invalid PDF size')
        return pdf


def verify_pdf(content):
    if len(content)>MAX_PDF or len(content)<1024 or not content.startswith(b'%PDF-'): raise ValueError('Response is not a valid size PDF')
    import pymupdf
    try:
        with pymupdf.open(stream=content,filetype='pdf') as doc:
            if doc.is_encrypted or doc.page_count<1: raise ValueError('Unreadable PDF')
            return doc.page_count
    except MemoryError: raise
    except Exception as exc:
        # PyMuPDF may raise a format-specific MuPDF exception during open or page access.
        raise ValueError('Unreadable PDF') from exc


def temporary(exc):
    if isinstance(exc,json.JSONDecodeError): return True
    if isinstance(exc,urllib.error.HTTPError): return exc.code not in (400,404,410,422)
    # Rejected licences, unsafe locations and malformed downloads are completed misses.
    return not isinstance(exc,(ValueError,zipfile.BadZipFile))


def retrieve(record):
    errors=[]
    try: record=identify(record)
    except Exception as exc:
        if temporary(exc): errors.append(f'identifier lookup: {type(exc).__name__}')
    for resolver in (pmc_locations,europe_pmc_locations,unpaywall_locations,openalex_locations):
        try: locations=resolver(record)
        except Exception as exc:
            if temporary(exc): errors.append(f'{resolver.__name__}: {type(exc).__name__}')
            continue
        for location in locations:
            try:
                content,final_url=public_get(location['url'],MAX_PDF)
                if location['provider']=='Europe PMC': content=archive_pdf(content,location['pmcid'])
                pages=verify_pdf(content)
                return content,dict(location,final_url=final_url,pages=pages,bytes=len(content),sha256=hashlib.sha256(content).hexdigest(),identifier_match=record.get('identifier_match')),errors
            except Exception as exc:
                if isinstance(exc,urllib.error.HTTPError) and exc.code in (401,403): continue
                if temporary(exc): errors.append(f"{location['provider']} PDF: {type(exc).__name__}")
    return None,None,errors


def collect_one(store,record,old=None,on_attempt=None):
    id=record['id']; pdf=f'{PREFIX}pdf/{id}.pdf'
    status={'id':id,'checked_at':now(),'status':'not_found','doi':doi(record.get('doi')) or None,'pmid':pmid(record.get('pmid')) or None}
    def remove(source=None):
        store.delete(pdf)
        result=dict(old or status,status='excluded')
        if not old or old.get('status')!='excluded': result['checked_at']=now()
        if source: result['source']=source
        return result
    if record.get('excluded') or store.blocked(id): return remove()
    if on_attempt: on_attempt()
    content,source,errors=retrieve(record)
    if content is None: return dict(status,status='retry' if errors else 'not_found',errors=errors)
    if store.blocked(id): return remove(source)
    try:
        if store.conditional_writes:
            store.call('PUT',pdf,content,content_type='application/pdf',headers=match_header(None))
        elif store.exists(pdf):
            raise PreconditionFailed(pdf)
        else:
            store.call('PUT',pdf,content,content_type='application/pdf')
    except PreconditionFailed:
        # A concurrent upload may be between its byte and receipt writes. Never
        # overwrite it or attach this lookup's provenance to different bytes.
        current=store.call('GET',pdf)
        if current is None or hashlib.sha256(current).hexdigest()!=source['sha256']:
            if store.blocked(id): return remove()
            return dict(status,status='retry',errors=['PDF changed during collection'])
    if store.blocked(id): return remove(source)
    return dict(status,status='available',source=source)


def timestamp(value):
    if not value: return 0
    try:
        stamp=dt.datetime.fromisoformat(str(value).replace('Z','+00:00'))
        if not stamp.tzinfo: stamp=stamp.replace(tzinfo=dt.timezone.utc)
        return stamp.timestamp()
    except ValueError: return 0


def priority(row,retry):
    discovered=row.get('discovered_at')
    return (row['id'] not in retry,not row.get('kept'),not bool(discovered),-timestamp(discovered),row['id'])


def update_object(store,key,default,update):
    if not store.conditional_writes:
        current=store.get(key,default)
        value=update(current)
        if current!=value: store.put(key,value)
        return value
    for attempt in range(6):
        current,etag=store.get_with_etag(key,default)
        value=update(current)
        if current==value: return value
        try:
            store.put_if_match(key,value,etag)
            return value
        except PreconditionFailed:
            if attempt==5: raise
            time.sleep(.025*2**attempt)


def resolve_status(store,id,original,intended,indexed,receipt,blocked):
    pdf=f'{PREFIX}pdf/{id}.pdf'
    candidates=[s for s in (receipt,indexed,intended) if s]
    concurrent_exclusion=next((s for s in (receipt,indexed) if s and s!=original and s.get('status')=='excluded'),None)
    if blocked or concurrent_exclusion:
        store.delete(pdf)
        result=dict(concurrent_exclusion or intended,status='excluded')
        if not result.get('source'):
            source=next((s['source'] for s in candidates if s.get('source')),None)
            if source: result['source']=source
        return result

    if intended.get('reconciliation_error'):
        return intended
    if receipt==intended and indexed==original and intended['status']!='available':
        if timestamp(intended.get('checked_at'))>timestamp((indexed or {}).get('checked_at')):
            return intended
    copies=[s for s in candidates if s.get('status')=='available']
    if copies and store.exists(pdf):
        checksums={(s.get('source') or {}).get('sha256') for s in copies}
        if len(checksums)==1: return copies[0]
        raw=store.call('GET',pdf)
        digest=hashlib.sha256(raw).hexdigest() if raw is not None else None
        for copy in copies:
            if digest and (copy.get('source') or {}).get('sha256')==digest: return copy
        return dict(intended,status='retry')

    changes=[s for s in candidates if s!=original and s.get('status')!='available']
    if changes:
        return max(changes,key=lambda s:timestamp(s.get('checked_at')))
    if intended['status']=='available': return dict(intended,status='retry')
    return intended


def commit_status(store,id,original,intended,live,local_exclusions):
    def reconcile(receipt):
        blocked=id in local_exclusions or store.blocked(id)
        resolved=resolve_status(store,id,original,intended,live,receipt,blocked)
        if intended.get('handled_retry') and resolved['status'] in ('available','not_found'):
            resolved=dict(resolved,handled_retry=intended['handled_retry'])
        return resolved
    return update_object(store,f'{PREFIX}status/{id}.json',None,reconcile)


def commit_index(store,dirty,local_exclusions=()):
    """Rebase this checkpoint's changed IDs on each fresh index and receipt."""
    def merge(current):
        merged=dict(current)
        for id,(original,intended) in dirty.items():
            live=current.get(id)
            if original is not None and live is None and id not in local_exclusions and not store.blocked(id):
                continue  # A concurrent deletion wins over the stale writer.
            merged[id]=commit_status(store,id,original,intended,live,local_exclusions)
        return merged
    index=update_object(store,PREFIX+'index.json',{},merge)
    dirty.clear()
    return index


def publish_summary(store,summary,revision):
    def update(previous):
        committed=store.get(PREFIX+'index.json',{})
        counts=dict(Counter(row['status'] for row in committed.values()))
        if previous.get('revision',0)>revision:
            if counts==previous.get('counts'): return previous
            return dict(previous,revision=previous['revision']+1,counts=counts)
        return dict(summary,revision=revision,counts=counts)
    return update_object(store,PREFIX+'summary.json',{},update)


def save_history(store,status):
    stamp=status['checked_at'].replace(':','-')
    store.put(f"{PREFIX}history/{status['id']}/{stamp}-{uuid.uuid4().hex}.json",status)


def clear_retry(store,id,etag):
    if store.conditional_writes and etag is not None:
        try: store.delete_if_match(f'{PREFIX}retry/{id}.json',etag)
        except PreconditionFailed: pass  # A fresh include queued another attempt.


def present_pdfs(store):
    prefix=PREFIX+'pdf/'
    return {id for key in store.keys(prefix) if key.endswith('.pdf')
            and ID.fullmatch(id:=key[len(prefix):-4])}


def run(chapter,max_records,deadline,target=None,report=None):
    targeted=target is not None
    store=R2(BUCKETS[chapter])
    if targeted and chapter!='aphasia':
        require_ready(chapter,store)
        rows=target
    elif targeted:
        registered={r['id']:r for r in candidates(chapter,store,target)}
        rows=[{**item,**registered[item['id']]} for item in target]
    else: rows=candidates(chapter,store)
    rows=[r for r in rows if ID.fullmatch(str(r.get('id','')))]
    store.conditional_writes=store.verify_conditions()
    per_record=targeted and not store.conditional_writes
    if per_record:
        print(f'{chapter}: monthly collection uses per-record storage.',flush=True)
    elif not store.conditional_writes:
        print(f'Warning: {chapter} uses single-writer REST checkpoints. Run only one full collector for this bucket.',flush=True)
    index={} if per_record else store.get(PREFIX+'index.json',{})
    legacy_index=None
    dirty={}
    receipts={}
    blocked=set();kept=set()
    if not targeted:
        for item in store.entries(PREFIX+'decisions/'):
            decision=store.decision(item)
            id=item['key'].split('/')[2]
            if decision.get('decision')=='exclude': blocked.add(id)
            if decision.get('decision')=='include': kept.add(id)
        # A saved exclusion may refer to an ID already removed from the register.
        known={r['id'] for r in rows}
        rows.extend({'id':id} for id in blocked-known if ID.fullmatch(id))
        present=present_pdfs(store)
        for id in present:
            original=index.get(id)
            receipt=store.get(f'{PREFIX}status/{id}.json')
            if receipt and (not original or timestamp(receipt.get('checked_at'))>timestamp(original.get('checked_at'))):
                receipts[id]=receipt
                dirty[id]=(original,receipt)
            elif not receipt and original:
                dirty[id]=(original,original)
        retries={}
        for item in store.entries(PREFIX+'retry/'):
            id=Path(item['key']).stem
            etag=item.get('etag')
            if etag is None:
                if store.conditional_writes: _,etag=store.get_with_etag(item['key'])
                else: etag=hashlib.sha256(json.dumps(store.get(item['key']),sort_keys=True).encode()).hexdigest()
            if not etag or str(etag).strip('"')!=index.get(id,{}).get('handled_retry'):
                retries[id]=etag
    else:
        present=set();retries={}

    local_exclusions={r['id'] for r in rows if r.get('excluded')}
    markers={};processed=0;todo=[];finished=set()
    def checkpoint(running):
        nonlocal index
        revision=time.time_ns()
        if targeted and not running:
            for id in finished:
                old=index.get(id)
                if old and old['status']=='available': dirty.setdefault(id,(old,old))
        if per_record:
            for id,(original,intended) in dirty.items():
                index[id]=commit_status(store,id,original,intended,None,local_exclusions)
            dirty.clear()
        else:
            index=commit_index(store,dirty,local_exclusions)
        for id,etag in markers.items():
            if index.get(id,{}).get('status') in ('available','not_found'): clear_retry(store,id,etag)
        markers.clear()
        if targeted:
            for id in finished:
                result=index.get(id) or {'status':'retry'}
                source=result.get('source') or {}
                report['records'][id]=dict(chapter=chapter,status=result['status'],
                                           **{k:source.get(k) or '' for k in ('provider','licence','version')})
            return
        summary=dict(chapter=chapter,updated=now(),candidates=len(rows),processed_this_run=processed,
                     remaining_this_pass=len(todo)-processed,running=running)
        return publish_summary(store,summary,revision)

    try:
        for row in rows:
            if targeted and time.monotonic()>=deadline: break
            id=row['id']
            if targeted:
                receipt=store.get(f'{PREFIX}status/{id}.json')
                if receipt:
                    if per_record: index[id]=receipt
                    else: receipts[id]=receipt
            original=index.get(id)
            old=receipts.get(id) or original or {}
            prior_identity=original or {}
            if per_record and not old and (row.get('doi') or row.get('pmid')):
                # Older indexes can carry identifiers even when a receipt is absent.
                # Consult them only for identity, never for monthly cache hits.
                if legacy_index is None: legacy_index=store.get(PREFIX+'index.json',{})
                prior_identity=legacy_index.get(id,{})
            if row.get('excluded') or ((id in blocked or targeted) and store.blocked(id)):
                status=collect_one(store,dict(row,excluded=True),old)
                dirty[id]=(original,status);finished.add(id)
                continue
            conflict=row.get('reconciliation_error')
            if any(previous.get(k) and row.get(k) and form(previous[k])!=form(row[k])
                   for previous in (old,prior_identity) for k,form in (('doi',doi),('pmid',str))):
                conflict=f'Conflicting collected identifiers for {id}'
            if conflict:
                print(f'{chapter}: {conflict}; retry after identity reconciliation.',flush=True)
                status=dict(old or prior_identity,id=id,status='retry',checked_at=now(),reconciliation_error=conflict)
                save_history(store,status)
                dirty[id]=(original,status)
                finished.add(id)
                continue
            if id in kept: row['kept']=True
            if old.get('status')=='available' and (store.exists(f'{PREFIX}pdf/{id}.pdf') if targeted else id in present):
                if id in retries and retries[id] is not None:
                    dirty[id]=(original,dict(old,handled_retry=str(retries[id]).strip('"')))
                    markers[id]=retries[id]
                if targeted:
                    dirty[id]=(original,old);finished.add(id)
                continue
            if (targeted or id in retries or old.get('status') in (None,'excluded','available')
                or time.time()-timestamp(old.get('checked_at'))>(86400 if old['status']=='retry' else 30*86400)):
                todo.append(row)
        todo.sort(key=lambda row:priority(row,retries))
        print(f'{chapter.title()}: {len(rows):,} candidates; {len(todo):,} due.',flush=True)
        for row in todo:
            used=report['chapters'][chapter]['attempted'] if targeted else processed
            if used>=max_records or time.monotonic()>=deadline: break
            id=row['id'];original=index.get(id);old=receipts.get(id) or original
            if targeted:
                etag=None
                if store.conditional_writes: _,etag=store.get_with_etag(f'{PREFIX}retry/{id}.json')
                def started(): report['chapters'][chapter]['attempted']+=1
                status=collect_one(store,row,old,started)
            else:
                etag=retries.get(id)
                status=collect_one(store,row,old)
            if etag is not None and status['status'] not in ('retry','excluded'):
                status['handled_retry']=str(etag).strip('"')
            dirty[id]=(original,status)
            finished.add(id)
            save_history(store,status)
            if status['status'] not in ('retry','excluded'): markers[id]=etag
            processed+=1
            print(f"[{chapter} {processed}/{min(max_records,len(todo))}] {id} — {status['status']}",flush=True)
            if processed%10==0: checkpoint(True)
    finally:
        summary=checkpoint(False)
        if summary: print(json.dumps(summary),flush=True)
    if targeted and len(finished)<len(rows):
        raise RuntimeError(f'{len(rows)-len(finished)} candidates unfinished at the record or time limit')
    return summary


def run_collections(chapters,max_records,deadline):
    """Isolate PDF parsers and storage writers: at most one process per collection."""
    if len(chapters)==1:
        try: run(chapters[0],max_records,deadline); return False
        except Exception as exc:
            print(json.dumps({'chapter':chapters[0],'error':str(exc)}),flush=True)
            return True
    print('Running '+', '.join(chapters)+' together, one process per collection.',flush=True)
    failed=False
    with ProcessPoolExecutor(max_workers=min(3,len(chapters))) as pool:
        pending={pool.submit(run,chapter,max_records,deadline):chapter for chapter in chapters}
        for future in as_completed(pending):
            try: future.result()
            except Exception as exc:
                print(json.dumps({'chapter':pending[future],'error':str(exc)}),flush=True)
                failed=True
    return failed

def worklist(path,chapter):
    rows=json.loads(path.read_text())
    if not isinstance(rows,list): raise ValueError('Candidate file must be a JSON array')
    unique={}
    prefixes={'aphasia':'C','dysphagia':'DYS-','practice':'PLE-'}
    for row in rows:
        if not isinstance(row,dict): raise ValueError('Expected a candidate object')
        id=row.get('id');group=row.get('chapter')
        if (not isinstance(id,str) or not ID.fullmatch(id) or not isinstance(group,str) or group not in prefixes
            or not id.startswith(prefixes[group]) or chapter not in ('all',group)):
            raise ValueError(f'Invalid candidate ID or chapter: {id!r} / {group!r}')
        if 'authors' in row and (not isinstance(row['authors'],list) or not all(isinstance(a,str) for a in row['authors'])):
            raise ValueError(f'Invalid author list for {id}')
        for field in ('title','first_author','doi','pmid','journal','abstract','discovered_at'):
            if field in row and not isinstance(row[field],str): raise ValueError(f'Invalid {field} for {id}')
        if row.get('pmid') and not re.fullmatch('[0-9]+',row['pmid']): raise ValueError(f'Invalid PMID for {id}')
        if 'sources' in row and not isinstance(row['sources'],list): raise ValueError(f'Invalid sources for {id}')
        if unique.setdefault(id,row)!=row: raise ValueError(f'Conflicting worklist entries for {id}')
    return list(unique.values())


def write_report(path,report):
    path.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',dir=path.parent,delete=False) as handle:
        name=Path(handle.name)
        try:
            json.dump(report,handle,indent=2,ensure_ascii=False);handle.write('\n')
            handle.flush();os.fsync(handle.fileno())
        except BaseException:
            name.unlink(missing_ok=True)
            raise
    try: os.replace(name,path)
    finally: name.unlink(missing_ok=True)


def run_targeted(rows,path,max_records,deadline):
    report={'chapters':{chapter:dict(attempted=0,available=0,not_found=0,retry=0,excluded=0) for chapter in BUCKETS},
            'records':{r['id']:dict(chapter=r['chapter'],status='retry',provider='',licence='',version='') for r in rows}}
    failed=False
    try:
        for chapter in BUCKETS:
            group=[r for r in rows if r['chapter']==chapter]
            if not group: continue
            try: run(chapter,max_records,deadline,group,report)
            except Exception as exc:
                failed=True
                print(f'{chapter}: {exc}',flush=True)
            max_records-=report['chapters'][chapter]['attempted']
    finally:
        for result in report['records'].values():
            report['chapters'][result['chapter']][result['status']]+=1
        report['updated']=now()
        write_report(path,report)
    return failed


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chapter',choices=[*BUCKETS,'all'],default='all')
    parser.add_argument('--max-records',type=int,default=500)
    parser.add_argument('--minutes',type=int,default=45)
    parser.add_argument('--wrangler',help='Path to signed-in Wrangler; refreshes existing OAuth access without displaying credentials')
    parser.add_argument('--account-id',help='Cloudflare account ID (or set CLOUDFLARE_ACCOUNT_ID)')
    parser.add_argument('--candidates-file',type=Path,help='Exact monthly candidate worklist')
    parser.add_argument('--summary-out',type=Path,help='Atomic per-ID monthly PDF report')
    args=parser.parse_args()
    if bool(args.candidates_file)!=bool(args.summary_out): parser.error('Supply --candidates-file and --summary-out together')
    if args.candidates_file and args.candidates_file.resolve()==args.summary_out.resolve():
        parser.error('Candidate input and summary output require distinct paths')
    if args.wrangler: os.environ['STROKE_KB_WRANGLER']=args.wrangler
    if args.account_id: os.environ['CLOUDFLARE_ACCOUNT_ID']=args.account_id
    chapters=list(BUCKETS) if args.chapter=='all' else [args.chapter]
    if args.max_records<0 or args.minutes<1: parser.error('Use a non-negative record limit and a positive time limit')
    try:
        deadline=time.monotonic()+args.minutes*60
        if args.candidates_file:
            try: rows=worklist(args.candidates_file,args.chapter)
            except (ValueError,OSError) as exc: parser.error(str(exc))
            failed=run_targeted(rows,args.summary_out,args.max_records,deadline)
        else: failed=run_collections(chapters,args.max_records,deadline)
    except KeyboardInterrupt:
        print('Stopped. Saved PDFs and checkpoints remain; run the same command to resume.',flush=True)
        raise SystemExit(130) from None
    if failed: raise SystemExit(1)

if __name__=='__main__': main()
