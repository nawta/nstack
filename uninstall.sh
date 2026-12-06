#!/usr/bin/env bash
set -euo pipefail
if [[ $# -eq 0 ]]; then
  echo 'Usage: uninstall.sh --host claude|codex|both --scope user|project [options]' >&2
  exit 2
fi
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3,11) else 1)' || { echo 'Python 3.11 or later is required' >&2; exit 2; }
exec python3 "$(dirname "$0")/bin/nstack" uninstall "$@"
