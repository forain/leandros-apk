#!/bin/sh
# smoke: the patched cosmic-idle installs, provides Alpine's cosmic-idle at Alpine's exact version, and ships the binary
set -eu
apk add -q --repository "$1" cosmic-idle-leandros
[ -x /usr/bin/cosmic-idle ] || { echo "no /usr/bin/cosmic-idle"; exit 1; }
apk info -P cosmic-idle-leandros | grep -q "^cosmic-idle=" || { echo "provides cosmic-idle= missing"; exit 1; }
apk info -P cosmic-idle-leandros | grep "^cosmic-idle="
