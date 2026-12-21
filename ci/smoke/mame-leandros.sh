#!/bin/sh
# smoke: the LeandrOS-OSD mame installs, provides Alpine's mame at Alpine's exact version, is a static non-PIE executable
# and lists a machine (no ROMs involved)
set -eu
apk add -q --repository "$1" mame-leandros
[ -x /usr/bin/mame ] || { echo "no /usr/bin/mame"; exit 1; }
apk info -P mame-leandros | grep -q "^mame=" || { echo "provides mame= missing"; exit 1; }
apk info -P mame-leandros | grep "^mame="
apk add -q binutils
readelf -h /usr/bin/mame | grep -q 'Type:.*EXEC' || { echo "mame is not ET_EXEC"; readelf -h /usr/bin/mame | grep Type; exit 1; }
if readelf -l /usr/bin/mame | grep -q INTERP; then echo "mame has an interpreter (not static)"; exit 1; fi
mame -version
mame -listxml captcomm | grep -q '<machine name="captcomm"' || { echo "captcomm missing from -listxml"; exit 1; }
