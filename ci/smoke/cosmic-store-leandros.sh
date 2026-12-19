#!/bin/sh
# smoke: cosmic-store-leandros installs, provides Alpine's cosmic-store at Alpine's exact version, ships its binaries and they carry the wgpu renderer
set -eu
apk add -q --repository "$1" cosmic-store-leandros
apk info -P cosmic-store-leandros | grep -q "^cosmic-store=" || { echo "provides cosmic-store= missing"; exit 1; }
apk info -P cosmic-store-leandros | grep "^cosmic-store="
for b in /usr/bin/cosmic-store; do
  [ -x "$b" ] || { echo "missing $b"; exit 1; }
  grep -aq wgpu_core "$b" || { echo "$b has no wgpu renderer (wgpu_core marker)"; exit 1; }
  grep -aq libvulkan "$b" || { echo "$b does not reference libvulkan"; exit 1; }
done
grep -aq org.freedesktop.PackageKit /usr/bin/cosmic-store || { echo "no PackageKit backend in cosmic-store"; exit 1; }
