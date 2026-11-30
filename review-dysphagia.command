#!/bin/bash
set -euo pipefail
dys_root="$(cd "$(dirname "$0")" && pwd)"
# Resolve the installed shortcut as well as a normal checkout invocation.
if [[ -L "$0" ]]; then
  dys_target="$(readlink "$0")"
  [[ "$dys_target" = /* ]] || dys_target="$dys_root/$dys_target"
  dys_root="$(cd "$(dirname "$dys_target")" && pwd)"
fi
dys_common="$(git -C "$dys_root" rev-parse --path-format=absolute --git-common-dir)"
dys_python="${STROKE_KB_PYTHON:-}"
if [[ -z "$dys_python" ]]; then
  for dys_candidate in "$dys_root/.venv/bin/python" "$(dirname "$dys_common")/.venv/bin/python"; do
    if [[ -x "$dys_candidate" ]]; then dys_python="$dys_candidate"; break; fi
  done
fi
if [[ -z "$dys_python" || ! -x "$dys_python" ]]; then
  echo 'Project Python is missing. Set up the project environment first (see README.md).' >&2
  exit 1
fi
exec "$dys_python" -u "$dys_root/scripts/run_dysphagia_review.py" "$@"
