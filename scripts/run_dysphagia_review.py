"""Review the latest Dysphagia extraction batch without re-extracting papers."""
import argparse
import re
import sys
from pathlib import Path

from run_dysphagia_batch import ROOT, SAVED, read, run_command

MODEL = 'gemma4:26b'
BASE = Path.home() / 'Documents/agent-work/stroke-aphasia-kb'


def latest_batch(base):
    # Use the launch timestamp, not modification times changed by later reviews.
    candidates = []
    for folder in base.glob('dysphagia-batch-*'):
        match = re.fullmatch(r'dysphagia-batch-(\d{8}-\d{6})(?:-.+)?', folder.name)
        if folder.is_dir() and match:
            candidates.append((match[1], folder))
    if not candidates:
        raise ValueError(f'No Dysphagia batch found in {base}. Extract papers first, or use --batch PATH.')
    newest = max(stamp for stamp, _ in candidates)
    matches = [folder for stamp, folder in candidates if stamp == newest]
    if len(matches) != 1:
        raise ValueError('Several batches have the latest timestamp. Select one with --batch PATH.')
    return matches[0]


def ready_papers(folder):
    extraction = folder / 'extraction'
    config_path = extraction / 'batch-config.json'
    if not config_path.is_file():
        raise ValueError('This batch has no saved extraction configuration yet. Let extraction finish.')
    config = read(config_path)
    manifest = config.get('manifest', {})
    papers = manifest.get('papers', [])
    if (config.get('profile') != 'relationships' or manifest.get('chapter') != 'dysphagia'
            or not papers or any(p.get('chapter') != 'dysphagia' for p in papers)):
        raise ValueError('This is not a Dysphagia relationship extraction batch.')
    keys = [p.get('key', '') for p in papers]
    if len(set(keys)) != len(keys) or any(not re.fullmatch(r'[A-Za-z0-9_-]+', key) for key in keys):
        raise ValueError('The batch contains invalid or duplicate paper keys.')
    incomplete = []
    for key in keys:
        path = extraction / key / 'status.json'
        if not path.is_file() or read(path).get('status') != 'awaiting_independent_review':
            incomplete.append(key)
    if incomplete:
        raise ValueError(f'{len(incomplete)} of {len(keys)} papers are unfinished or failed. '
                         'Finish or resolve extraction first. No review started.')
    return keys


def review_batch(folder, check=False, run=run_command):
    folder = folder.expanduser().resolve()
    print(f'\nDysphagia batch: {folder}', flush=True)
    sys.path.insert(0, str(ROOT))
    from kb import active_jobs
    if active_jobs():
        raise ValueError('Extraction, review or PDF preparation is still running. Let it finish, then run this shortcut again.')
    keys = ready_papers(folder)
    output = folder / 'review'
    print(f'{len(keys)} extracted papers · reviewer {MODEL}', flush=True)
    print(f'Review folder: {output}', flush=True)
    if check:
        print('Ready for review. Preview only: no models started or files changed.')
        return 0
    status = output / 'batch-status.json'
    previous_status_time = status.stat().st_mtime_ns if status.is_file() else None
    rc = run([sys.executable, '-u', ROOT / 'kb.py', 'review',
              '--run-dir', folder / 'extraction', '--output-dir', output,
              '--model', MODEL, '--run'])
    if (rc not in (0, 1) or not status.is_file()
            or status.stat().st_mtime_ns == previous_status_time):
        raise RuntimeError('Review stopped. Existing work is preserved; check the messages above.')
    result = read(status)
    rows = result.get('papers', [])
    if (result.get('skipped') or len(rows) != len(keys)
            or {r.get('paper') for r in rows} != set(keys)
            or any(r.get('status') not in SAVED for r in rows)
            or any(not (output / key / 'review.html').is_file() for key in keys)):
        raise RuntimeError(f'Some review packets failed or are missing. Existing work is preserved. See {status}.')
    revisions = sum(r['status'] == 'requires_revision' for r in rows)
    print(f'\nFinished: {len(keys)} review packets saved; {revisions} have unresolved source checks.', flush=True)
    print(f'Open each paper’s review.html in: {output}', flush=True)
    print('Human review is required. Nothing approved or published.', flush=True)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--batch', type=Path, help='Choose a particular batch folder instead of the latest')
    parser.add_argument('--check', action='store_true', help='Show the selected batch and check extraction readiness; no inference or file changes')
    args = parser.parse_args(argv)
    try:
        return review_batch(args.batch or latest_batch(BASE), check=args.check)
    except KeyboardInterrupt:
        print('\nStopped. Existing work is preserved. Nothing approved or published.', file=sys.stderr)
        return 130
    except (ValueError, RuntimeError, OSError, KeyError) as exc:
        print(f'\n{exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
