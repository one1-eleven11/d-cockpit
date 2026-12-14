#!/usr/bin/env bash
# Copy the static site into _site. Jekyll is intentionally not used: the
# Primer theme would replace the v04 documents. CNAME is copied byte for
# byte so the Pages artifact keeps the custom domain.
set -euo pipefail

root=$(cd "$(dirname "$0")/.." && pwd)
site="$root/_site"

rm -rf "$site"
mkdir -p "$site"

cp "$root/CNAME" "$root/index.html" "$root/impressum.html" "$root/datenschutz.html" "$site/"
cp -a "$root/css" "$root/fonts" "$root/svg" "$root/js" "$site/"

python3 "$root/script/check-site.py" "$site"
