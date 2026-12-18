#!/bin/sh
# smoke: the built portal installs next to Alpine's dependencies and starts far enough to print its version
set -eu
apk add -q --repository "$1" xdg-desktop-portal-leandros
bin=/usr/libexec/xdg-desktop-portal
[ -x "$bin" ] || bin=$(apk info -qL xdg-desktop-portal-leandros | grep 'libexec/xdg-desktop-portal$' | sed 's#^#/#' | head -1)
"$bin" --version
