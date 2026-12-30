#!/bin/sh
# smoke: installs without online accounts and password store, every library is found, and the backends the desktop uses are there
set -eu
apk add -q --repository "$1" gvfs-leandros
for p in gnome-online-accounts gnome-keyring libsecret libmsgraph gtk4.0; do
  ! apk info -qe "$p" || { echo "$p came in with gvfs-leandros"; exit 1; }
done
d=/usr/libexec/gvfs
for f in gvfsd gvfsd-trash gvfsd-sftp gvfs-udisks2-volume-monitor; do
  [ -x "$d/$f" ] || { echo "$f missing"; exit 1; }
  # musl's ldd lists what it cannot find on stderr and then fails
  ldd "$d/$f" > /tmp/ldd.out 2>&1 || { cat /tmp/ldd.out; exit 1; }
done
[ ! -e "$d/gvfsd-onedrive" ] || { echo "OneDrive must not ship in our package"; exit 1; }
apk info -P gvfs-leandros | grep -q "^gvfs=" || { echo "provides gvfs= missing"; exit 1; }
