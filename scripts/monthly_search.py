#!/usr/bin/env python3
"""Monthly PubMed reference discovery. Never changes screening decisions or KB findings.

Subscription databases are covered by saved alerts (screening/monthly-alerts.json),
collected by monthly_alerts.py; their status on Coverage comes from that registry."""
import argparse
import datetime as dt
import hashlib
import json
import subprocess
from pathlib import Path
import screen
import screening as S
from monthly_alerts import family_name

ROOT = Path(__file__).resolve().parents[1]
RECONCILIATION_VERSION = 1


def queries():
    config = S.load_strategies(ROOT)
    for st in S.question_strategies(config):
        yield {'chapter': 'aphasia', 'strategy': st['id'], 'query': S.expand_query(config, st['id'], 'pubmed'),
               'years': S.year_window(S.strategy_years(config, st['id'])), 'validation': config['status']}
    data = json.loads(subprocess.check_output(['node', '--input-type=module', '-e',
        "const m=await import(process.argv[1]);console.log(JSON.stringify(m.DATABASES.find(d=>d.id==='pubmed')))",
        (ROOT/'explorer/dysphagia-search/data.js').as_uri()], text=True))
    yield {'chapter': 'dysphagia', 'strategy': 'stroke_swallowing', 'query': data['query'],
           'years': (2000, None), 'validation': 'pilot; headings and executed history require verification'}
    manifest = json.loads((ROOT/'screening/practice/import-manifest.json').read_text())
    found = {}
    for f in manifest['files']:
        if f['database'] == 'pubmed' and f.get('query'):
            key = f['strategy']
            if key in found and found[key] != f['query']:
                raise ValueError('Conflicting Practice query histories')
            found[key] = f['query']
    for sid, query in found.items():
        yield {'chapter': 'practice', 'strategy': sid, 'query': query, 'years': (None, None),
               'validation': 'export manifest; executed limits require verification'}


def identity(row):
    pmid = str(row.get('pmid') or '').strip()
    if not pmid:
        raise ValueError('PubMed result missing PMID')
    return pmid


def collect(output, state_path, fetch=screen.pubmed_search, specs=None):
    output.mkdir(parents=True, exist_ok=True)
    previous = json.loads(state_path.read_text()) if state_path.exists() else {}
    state = dict(previous)
    report, candidates = [], {}
    for spec in list(queries() if specs is None else specs):
        key = spec['chapter'] + ':' + spec['strategy']
        fingerprint = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()
        record = dict(spec, database='pubmed', date=dt.datetime.now(dt.timezone.utc).isoformat(), fingerprint=fingerprint)
        try:
            rows, total = fetch(spec['query'], years=tuple(spec['years']), max_results=1000000)
            ids = {identity(r) for r in rows}
            if len(ids) != total:
                raise ValueError(f'Incomplete retrieval: {len(ids)} unique of {total}; state unchanged')
            old = previous.get(key)
            baseline = old is None or old.get('fingerprint') != fingerprint
            seen = set(old['pmids']) if old else set()
            new = ids - seen
            reconciliation = baseline or old.get('reconciliation_version') != RECONCILIATION_VERSION
            staged = ids if reconciliation else new
            record.update(status='baseline' if baseline else 'complete', hits=total, retrieved=len(ids),
                          new_unique=None if baseline else len(new), reconciliation=reconciliation,
                          staged_unique=len(staged), reconciliation_unique=len(staged) if reconciliation else 0)
            # Delivery matches staged publications against the chapter screening register.
            for row in rows:
                pmid = identity(row)
                if pmid not in staged:
                    continue
                rid = spec['chapter'] + ':' + pmid
                authors = row.get('authors') or []
                target = candidates.setdefault(rid, dict(row, id=rid, chapter=spec['chapter'], sources=[],
                    first_author=family_name(authors[0]) if isinstance(authors, list) and authors else '',
                    **({'abstract_source': 'pubmed'} if row.get('abstract') else {})))
                target['sources'].append({'strategy': spec['strategy'], 'fingerprint': fingerprint, 'database': 'pubmed'})
            state[key] = {'fingerprint': fingerprint, 'pmids': sorted(ids | seen), 'last_success': record['date'],
                          'reconciliation_version': RECONCILIATION_VERSION}
        except (Exception, SystemExit) as exc:
            record.update(status='failed', error=str(exc))
        report.append(record)
    (output/'candidates.json').write_text(json.dumps(list(candidates.values()), indent=2)+'\n')
    (output/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2)+'\n')
    summary = '\n'.join(f"- {r['chapter']} / {r.get('strategy',r['database'])}: {r['status']}" for r in report)
    (output/'summary.txt').write_text(summary+'\n')
    print(summary)
    return int(any(r['status'] == 'failed' for r in report))


if __name__ == '__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--state', type=Path, required=True)
    p.add_argument('--plan', action='store_true')
    a=p.parse_args()
    if a.plan:
        print(json.dumps(list(queries()), indent=2))
    else:
        raise SystemExit(collect(a.output, a.state))
