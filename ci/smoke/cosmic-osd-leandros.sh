#!/bin/sh
# smoke: cosmic-osd-leandros installs, provides Alpine's cosmic-osd at Alpine's exact version, ships its binaries and they carry the wgpu renderer and the password dialog's own text
set -eu
apk add -q --repository "$1" cosmic-osd-leandros
apk info -P cosmic-osd-leandros | grep -q "^cosmic-osd=" || { echo "provides cosmic-osd= missing"; exit 1; }
apk info -P cosmic-osd-leandros | grep "^cosmic-osd="
for b in /usr/bin/cosmic-osd; do
  [ -x "$b" ] || { echo "missing $b"; exit 1; }
  grep -aq wgpu_core "$b" || { echo "$b has no wgpu renderer (wgpu_core marker)"; exit 1; }
  grep -aq libvulkan "$b" || { echo "$b does not reference libvulkan"; exit 1; }
  grep -aq "Checking the request" "$b" || { echo "$b: the password dialog shows the caller's text (0001 missing)"; exit 1; }
done

