"""Prepare the Participation pilot from the separate Practice screening collection."""
from prepare_dysphagia_batch import main

if __name__ == '__main__':
    try:
        raise SystemExit(main(chapter='participation'))
    except (ValueError, RuntimeError, OSError, KeyError) as error:
        raise SystemExit(f'Preparation stopped: {error}. No models or screening changes.')
