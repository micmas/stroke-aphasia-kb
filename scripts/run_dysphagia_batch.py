"""One-command preparation, extraction and provisional review; no publication."""
import argparse
import datetime as dt
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
MODELS = ('gemma4:31b', 'qwen3.8:27b', 'gemma4:26b')
SAVED = {'requires_revision', 'requires_source_review', 'requires_visual_review'}


def preflight():
    sys.path.insert(0, str(ROOT))
    from kb import active_jobs
    if active_jobs():
        raise RuntimeError('Another extraction, review or PDF preparation is running. Let it finish, then run this command again.')
    try:
        with urllib.request.urlopen('http://localhost:11434/api/tags', timeout=10) as response:
            tags = {m['name']: m['digest'] for m in json.load(response)['models']}
    except (OSError, ValueError, KeyError) as exc:
        raise RuntimeError('Cannot reach local Ollama. Open Ollama, then try again.') from exc
    missing = [m for m in MODELS if m not in tags]
    if missing:
        raise RuntimeError('Install these Ollama models first: ' + ', '.join(missing))
    if len({tags[m] for m in MODELS}) != 3:
        raise RuntimeError('The two extractors and reviewer must have different model weights.')


def run_command(args):
    # Keep subprocess arguments separate; paths and credentials never enter a shell.
    env = dict(os.environ, STROKE_KB_PYTHON=sys.executable)
    child = subprocess.Popen([str(a) for a in args], cwd=ROOT, env=env)
    try:
        return child.wait()
    except KeyboardInterrupt:
        if child.poll() is None:
            child.send_signal(signal.SIGINT)
        child.wait()
        raise


def read(path):
    return json.loads(path.read_text())


def run_batch(folder, limit=None, run=run_command, chapter="dysphagia", preview=False):
    manifest = folder / 'manifest.json'
    print(f'\nBatch folder: {folder}', flush=True)
    print(f'\n1/3 — Select eligible {chapter.title()} papers with local PDFs', flush=True)
    prepare = [ROOT / f'prepare-{chapter}.command', '--output', manifest]
    if limit is not None:
        prepare += ['--limit', str(limit)]
    rc = run(prepare)
    if rc not in (0, 1) or not manifest.is_file():
        raise RuntimeError('Paper preparation stopped. Check the message above; no extraction started.')
    cohort = read(manifest)
    if not cohort.get('papers'):
        print('No ready papers. Check the pending sources in manifest.json. No models started.', flush=True)
        return 0
    if rc:
        raise RuntimeError('Paper preparation reported an error. No extraction started.')
    count = len(cohort['papers'])
    if preview:
        print(f'Preview: {count} new papers ready. No models started. This preview does not reserve papers.', flush=True)
        return 0
    print(f'\n2/3 — Extract {count} papers with two independent local models', flush=True)
    cli = [sys.executable, '-u', ROOT / 'kb.py']
    rc = run(cli + ['extract', '--profile', 'relationships', '--manifest', manifest,
                    '--output-dir', folder / 'extraction', '--models', *MODELS[:2],
                    '--run', '--continue-on-error'])
    if rc:
        raise RuntimeError('Extraction stopped or some papers failed. Existing work is preserved; review has not started. Check extraction/batch-status.json and the messages above before resuming.')
    print(f'\n3/3 — Prepare source-review packets for {count} papers', flush=True)
    rc = run(cli + ['review', '--run-dir', folder / 'extraction', '--output-dir', folder / 'review',
                    '--model', MODELS[2], '--run'])
    status = folder / 'review' / 'batch-status.json'
    if rc not in (0, 1) or not status.is_file():
        raise RuntimeError('Review stopped. Existing work is preserved; check the messages above.')
    result = read(status)
    outcomes = result.get('papers', [])
    expected = {p['key'] for p in cohort['papers']}
    if (result.get('skipped') or len(outcomes) != count or
            {p.get('paper') for p in outcomes} != expected or
            any(p.get('status') not in SAVED for p in outcomes) or
            any(not (folder / 'review' / key / 'review.html').is_file() for key in expected)):
        raise RuntimeError('Some review packets failed or are missing. Check review/batch-status.json. Existing work is preserved.')
    revisions = sum(p['status'] == 'requires_revision' for p in outcomes)
    print(f'\nFinished: {count} review packets saved; {revisions} have unresolved source checks.', flush=True)
    print(f'Open each paper’s review.html in: {folder / "review"}', flush=True)
    print('Human review is required. Nothing approved or published.', flush=True)
    return 0


def main(argv=None, chapter="dysphagia"):
    parser = argparse.ArgumentParser(description=f'Start a new {chapter.title()} batch: select eligible local PDFs, extract, then prepare review packets.')
    parser.add_argument('--check', action='store_true', help='Check model readiness only; no screening access, files or inference')
    parser.add_argument('--limit', type=int, help='Optional maximum number of ready papers')
    if chapter == 'aphasia':
        parser.add_argument('--preview', action='store_true', help='Write a new-paper selection report only; no inference or sign-in')
    args = parser.parse_args(argv)
    if args.limit is not None and args.limit < 1:
        parser.error('--limit must be positive')
    folder = None
    try:
        common = Path(subprocess.check_output(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'], cwd=ROOT, text=True).strip())
        if args.check:
            preflight()
            print('Ready: local Ollama and all three models are available.' + (' Screening sign-in is checked when you start.' if chapter == 'dysphagia' else ' Aphasia uses locally applied screening decisions.'))
            return 0
        with (common / 'chapter-launcher.lock').open('a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise RuntimeError('A chapter batch launcher is already running.') from None
            if not getattr(args, 'preview', False):
                preflight()
            base = Path.home() / 'Documents/agent-work/stroke-aphasia-kb'
            base.mkdir(parents=True, exist_ok=True)
            prefix = chapter + '-batch-' + dt.datetime.now().strftime('%Y%m%d-%H%M%S') + '-'
            folder = Path(tempfile.mkdtemp(prefix=prefix, dir=base))
            return run_batch(folder, args.limit, chapter=chapter, preview=getattr(args, 'preview', False))
    except KeyboardInterrupt:
        print('\nStopped. Existing work is preserved. Review has not been approved.', flush=True)
        if folder:
            print(f'Batch folder: {folder}', flush=True)
        return 130
    except (RuntimeError, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f'\n{exc}', file=sys.stderr)
        if folder:
            print(f'Batch folder: {folder}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
