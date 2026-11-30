"""Single-command entry point for new Aphasia papers only."""
from run_dysphagia_batch import main

if __name__ == '__main__':
    raise SystemExit(main(chapter='aphasia'))
