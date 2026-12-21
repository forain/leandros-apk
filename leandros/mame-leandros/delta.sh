#!/bin/sh
# LeandrOS delta on Alpine's mame APKBUILD (stdin -> stdout). Alpine builds the SDL OSD with GroovyMAME/no-nag patches and
# splits subpackages (-common/-data/-plugins/-tools); we build the LeandrOS OSD (our patches replace Alpine's patch set) as one package.
# Only Alpine's version variables, url, pkgdesc and the upstream tarball checksum are taken from Alpine's text.
# Fails if Alpine's text no longer has what we take from it.
set -eu
D=$(dirname "$0")
in=/tmp/delta-in.$$; trap 'rm -f "$in"' EXIT
cat > "$in"
grep -q '^_pkgver=\${pkgver/\.}$' "$in" || { echo "delta.sh: Alpine's _pkgver line changed" >&2; exit 1; }
grep -q 'mame\$_pkgver.tar.gz$' "$in" || { echo "delta.sh: Alpine's source tarball line changed" >&2; exit 1; }
tsum=$(grep -E '^[0-9a-f]{128}  mame[0-9]+\.tar\.gz$' "$in") || { echo "delta.sh: no tarball checksum" >&2; exit 1; }
patches=$(grep -E '^	[0-9]{4}-.*\.patch$' "$in")
psums=$(grep -E '^[0-9a-f]{128}  [0-9]{4}-.*\.patch$' "$in")
# header: everything before arch=, without the GroovyMAME pin, with our description
sed -n '/^arch=/q;p' "$in" | grep -v '^_groovymame=' |
	sed -e 's/^pkgdesc="\(.*\)"$/pkgdesc="MAME with the LeandrOS OSD (Wayland\/KMS video, evdev input, PipeWire sound)"/' \
	    -e '/^# Maintainer/d' -e '/^# \(armhf\|loongarch64\|riscv64\):/d'
awk -v patches="$patches" -v sums="$psums" -v tsum="$tsum" '
	/^@PATCHES@$/ { print patches; next }
	/^@SUMS@$/ { print "sha512sums=\""; print tsum; print sums; print "\""; next }
	{ print }' "$D/body.in"
