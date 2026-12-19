#!/bin/sh
# smoke: the built portal installs next to Alpine's dependencies and starts far enough to print its version
set -eu
apk add -q --repository "$1" xdg-desktop-portal-leandros
bin=/usr/libexec/xdg-desktop-portal
[ -x "$bin" ] || bin=$(apk info -qL xdg-desktop-portal-leandros | grep 'libexec/xdg-desktop-portal$' | sed 's#^#/#' | head -1)
"$bin" --version
apk info -P xdg-desktop-portal-leandros | grep -q "^xdg-desktop-portal=" || { echo "provides xdg-desktop-portal= missing"; exit 1; }
# (Alpine's own xdg-document-portal may come in through install_if on our provides; ours must not own it)
! apk info -qL xdg-desktop-portal-leandros | grep -q 'libexec/xdg-document-portal$' || { echo "document portal must not ship in our package"; exit 1; }
