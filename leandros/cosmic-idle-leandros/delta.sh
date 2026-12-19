#!/bin/sh
# LeandrOS delta on Alpine's cosmic-idle APKBUILD (stdin -> stdout): arch (we build aarch64 and x86_64 only; Alpine's "all !..."
# made ci/build.sh skip the package) and the pkgdesc; the patch does the rest.
set -eu
. "$DELTA_LIB"
cat > $tmp
set_arch
add_desc "LeandrOS patch: screen-off inhibit does not wake"
cat $tmp
