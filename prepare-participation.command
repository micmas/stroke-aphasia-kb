#!/bin/bash
set -euo pipefail
dys_root="$(cd "$(dirname "$0")" && pwd)"
source "$dys_root/scripts/open_access_env.sh"
dys_papers="$("$oa_python" -c 'from pathlib import Path; import sys; print((Path(sys.argv[1])/"papers").resolve())' "$oa_primary_root")"
dys_remote=true
for dys_arg in "$@"; do
  case "$dys_arg" in
    --decisions-csv|--decisions-csv=*|--snapshot|--snapshot=*) dys_remote=false;;
  esac
done
if "$dys_remote"; then set -- --remote "$@"; fi
exec "$oa_python" -u "$oa_repo/scripts/prepare_participation_batch.py" \
  "${oa_auth_args[@]}" \
  --pdf-dir "$dys_papers/_incoming/open-access/practice" "$@"
