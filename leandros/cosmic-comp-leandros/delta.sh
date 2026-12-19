#!/bin/sh
# LeandrOS delta on Alpine's cosmic-comp APKBUILD (stdin -> stdout). Fails if Alpine's text no longer matches.
set -eu
sed \
  -e 's/^arch="aarch64 loongarch64 x86_64"$/arch="aarch64 x86_64"/' \
  -e 's/^options="net"  # fetch dependencies$/options="net !check"  # fetch dependencies; no tests for the patched build/' \
  -e 's/cargo auditable build --release --frozen$/cargo auditable build --release --frozen --no-default-features/' \
  -e 's/^pkgdesc="\(.*\)"$/pkgdesc="\1 (LeandrOS patches, no systemd\/logind features)"/' |
tee /tmp/delta.$$ >/dev/null
for pat in '^arch="aarch64 x86_64"$' '^options="net !check"' 'frozen --no-default-features$' '^pkgdesc=.*LeandrOS'; do
  grep -q "$pat" /tmp/delta.$$ || { echo "delta.sh: Alpine APKBUILD changed, no match for $pat" >&2; rm -f /tmp/delta.$$; exit 1; }
done
cat /tmp/delta.$$; rm -f /tmp/delta.$$
