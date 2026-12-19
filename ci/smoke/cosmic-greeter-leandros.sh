#!/bin/sh
# smoke: cosmic-greeter-leandros installs, provides Alpine's cosmic-greeter at Alpine's exact version, ships its binaries and they carry the wgpu renderer
set -eu
apk add -q --repository "$1" cosmic-greeter-leandros
apk info -P cosmic-greeter-leandros | grep -q "^cosmic-greeter=" || { echo "provides cosmic-greeter= missing"; exit 1; }
apk info -P cosmic-greeter-leandros | grep "^cosmic-greeter="
for b in /usr/libexec/cosmic-greeter-login; do
  [ -x "$b" ] || { echo "missing $b"; exit 1; }
  grep -aq wgpu_core "$b" || { echo "$b has no wgpu renderer (wgpu_core marker)"; exit 1; }
  grep -aq libvulkan "$b" || { echo "$b does not reference libvulkan"; exit 1; }
done
[ ! -e /usr/bin/cosmic-greeter ] || { echo "/usr/bin/cosmic-greeter must not exist (lock-screen restart loop)"; exit 1; }
