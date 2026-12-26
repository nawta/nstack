#!/usr/bin/env bash
set -euo pipefail
if [[ $# -ne 1 ]]; then
  echo 'Usage: scripts/check_upstreams.sh CACHE_DIR' >&2
  exit 2
fi
mkdir -p "$1"
cache="$(cd "$1" && pwd)"
root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"
# The test module lists every upstream that a registry path points into.
names="$(python3 -m tests.test_upstream_paths --list)"
for name in $names; do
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
  export "$(python3 -m tests.test_upstream_paths --variable "$name")=$target"
done
python3 -m unittest tests.test_upstream_paths -v
