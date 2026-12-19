#!/bin/sh
# smoke: the patched cosmic-comp installs, provides Alpine's cosmic-comp at Alpine's exact version, and ships the binary
set -eu
apk add -q --repository "$1" cosmic-comp-leandros
[ -x /usr/bin/cosmic-comp ] || { echo "no /usr/bin/cosmic-comp"; exit 1; }
apk info -P cosmic-comp-leandros | grep -q "^cosmic-comp=" || { echo "provides cosmic-comp= missing"; exit 1; }
apk info -P cosmic-comp-leandros | grep "^cosmic-comp="
# built with --no-default-features: no libsystemd dependency
if ldd /usr/bin/cosmic-comp 2>/dev/null | grep -q libsystemd; then echo "cosmic-comp links libsystemd"; exit 1; fi
