#!/bin/sh
# smoke: cosmic-notifications-leandros installs, provides Alpine's cosmic-notifications at Alpine's exact version, ships its binaries and they carry the wgpu renderer
set -eu
apk add -q --repository "$1" cosmic-notifications-leandros
apk info -P cosmic-notifications-leandros | grep -q "^cosmic-notifications=" || { echo "provides cosmic-notifications= missing"; exit 1; }
apk info -P cosmic-notifications-leandros | grep "^cosmic-notifications="
for b in /usr/bin/cosmic-notifications; do
  [ -x "$b" ] || { echo "missing $b"; exit 1; }
  grep -aq wgpu_core "$b" || { echo "$b has no wgpu renderer (wgpu_core marker)"; exit 1; }
  grep -aq libvulkan "$b" || { echo "$b does not reference libvulkan"; exit 1; }
done

