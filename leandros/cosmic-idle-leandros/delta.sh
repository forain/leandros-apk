#!/bin/sh
# LeandrOS delta on Alpine's cosmic-idle APKBUILD (stdin -> stdout): only the pkgdesc; the patch does the rest.
set -eu
sed -e 's/^pkgdesc="\(.*\)"$/pkgdesc="\1 (LeandrOS patch: screen-off inhibit does not wake)"/' |
tee /tmp/delta.$$ >/dev/null
grep -q '^pkgdesc=.*LeandrOS' /tmp/delta.$$ || { echo "delta.sh: no pkgdesc match" >&2; rm -f /tmp/delta.$$; exit 1; }
cat /tmp/delta.$$; rm -f /tmp/delta.$$
