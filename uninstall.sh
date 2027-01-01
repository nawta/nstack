#!/usr/bin/env bash
set -euo pipefail
if [[ $# -eq 0 ]]; then
  echo 'Usage: uninstall.sh --host claude|codex|both --scope user|project [options]' >&2
  exit 2
fi
exec python3 "$(dirname "$0")/bin/nstack" uninstall "$@"
