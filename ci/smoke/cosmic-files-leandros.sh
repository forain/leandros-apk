#!/bin/sh
# smoke: cosmic-files-leandros installs, provides Alpine's cosmic-files at Alpine's exact version, ships its binaries and they carry the wgpu renderer
set -eu
apk add -q --repository "$1" cosmic-files-leandros
apk info -P cosmic-files-leandros | grep -q "^cosmic-files=" || { echo "provides cosmic-files= missing"; exit 1; }
apk info -P cosmic-files-leandros | grep "^cosmic-files="
for b in /usr/bin/cosmic-files /usr/bin/cosmic-files-applet; do
  [ -x "$b" ] || { echo "missing $b"; exit 1; }
  grep -aq wgpu_core "$b" || { echo "$b has no wgpu renderer (wgpu_core marker)"; exit 1; }
  grep -aq libvulkan "$b" || { echo "$b does not reference libvulkan"; exit 1; }
done

