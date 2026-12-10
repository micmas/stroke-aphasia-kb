#!/usr/bin/env python3
"""Monthly reference discovery. Never changes screening decisions or KB findings."""
import argparse
import datetime as dt
import hashlib
import json
import subprocess
from pathlib import Path
import screen
import screening as S

ROOT = Path(__file__).resolve().parents[1]
CORE = ['pubmed', 'scopus', 'psycinfo', 'embase', 'cinahl', 'web_of_science']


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
            record.update(status='baseline' if baseline else 'complete', hits=total, retrieved=len(ids),
                          new_unique=None if baseline else len(new))
            # A first run or changed query establishes a baseline, not a claim of new publications.
            for row in rows:
                pmid = identity(row)
                if baseline or pmid not in new:
                    continue
                rid = spec['chapter'] + ':' + pmid
                target = candidates.setdefault(rid, dict(row, id=rid, chapter=spec['chapter'], sources=[]))
                target['sources'].append({'strategy': spec['strategy'], 'fingerprint': fingerprint, 'database': 'pubmed'})
            state[key] = {'fingerprint': fingerprint, 'pmids': sorted(ids | seen), 'last_success': record['date']}
        except (Exception, SystemExit) as exc:
            record.update(status='failed', error=str(exc))
        report.append(record)
    for chapter in ('aphasia', 'dysphagia', 'practice'):
        for db in CORE[1:] + (['central', 'cdsr'] if chapter == 'dysphagia' else []):
            report.append({'chapter': chapter, 'database': db, 'status': 'blocked',
                           'reason': 'Institutional bibliographic search API entitlement and credentials not verified; use saved search/export until confirmed.'})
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
