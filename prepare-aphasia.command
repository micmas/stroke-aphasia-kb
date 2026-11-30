#!/bin/bash
set -euo pipefail
aph_root="$(cd "$(dirname "$0")" && pwd)"
aph_common="$(git -C "$aph_root" rev-parse --path-format=absolute --git-common-dir)"
aph_primary="$(dirname "$aph_common")"
aph_python="${STROKE_KB_PYTHON:-$aph_primary/.venv/bin/python}"
aph_history="$HOME/Documents/agent-work/stroke-aphasia-kb"
exec "$aph_python" -u "$aph_root/scripts/prepare_aphasia_new.py" \
  --repo "$aph_primary" --history-dir "$aph_history" --history-dir "$aph_primary/logs" "$@"
