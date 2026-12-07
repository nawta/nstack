#!/usr/bin/env bash
set -euo pipefail
if [[ $# -ne 1 ]]; then
  echo 'Usage: scripts/check_upstreams.sh CACHE_DIR' >&2
  exit 2
fi
cache="$1"
mkdir -p "$cache"
root="$(cd "$(dirname "$0")/.." && pwd)"
for name in gstack pstack; do
  repo="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]]["repo"])' "$root/registry/upstreams.json" "$name")"
  pin="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))[sys.argv[2]]["pinned_commit"])' "$root/registry/upstreams.json" "$name")"
  target="$cache/$name"
  if [[ ! -d "$target/.git" ]]; then
    git clone --no-checkout "$repo" "$target"
  fi
  if ! git -C "$target" cat-file -e "$pin^{commit}" 2>/dev/null; then
    git -C "$target" fetch origin "$pin"
  fi
  git -C "$target" checkout --detach "$pin"
done
NSTACK_UPSTREAM_GSTACK="$cache/gstack" NSTACK_UPSTREAM_PSTACK="$cache/pstack" \
  python3 -m unittest discover -s "$root/tests" -p test_upstream_paths.py -v
