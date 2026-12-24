#!/bin/sh
# LeandrOS delta on Alpine's gvfs APKBUILD (stdin -> stdout).
#   Alpine's main package carries the OneDrive backend, which needs gnome-online-accounts and with it GTK 4, libadwaita and
#   gst-plugins-bad, and it asks for a password store (gnome-keyring): over 100 MB on an image that wants USB sticks, the trash and
#   sftp. Left out: onedrive, google, goa, keyring (a share's password is asked for each time) and gcr.
# One package besides -lang: the backends Alpine splits off are not built. Alpine's own gvfs-smb, gvfs-nfs, gvfs-dav ... can still
# be added, they use the libraries of this package.
set -eu
. "$DELTA_LIB"
cat > $tmp
# multi-line subpackages= block -> ours. follow.py turned $pkgname into $_pkgname, a subpackage needs our name
awk '/^subpackages="$/ {skip=1; print "subpackages=\"$pkgname-lang\""; next} skip { if ($0 ~ /^\t?"$/) skip=0; next } {print}' $tmp > $tmp.2 && mv $tmp.2 $tmp
# the functions of the subpackages that are gone
awk '/^(full|fuse|smb|mtp|obexftp|gphoto2|avahi|cdda|dav|nfs|goa|afc)\(\) \{$/ {skip=1; next} skip && /^\}$/ {skip=0; getline; if ($0 != "") print; next} !skip {print}' $tmp > $tmp.2 && mv $tmp.2 $tmp
for d in avahi fuse3 gcr4 gnome-online-accounts libcdio-paranoia libgphoto2 libimobiledevice libmtp libnfs libsecret msgraph samba; do
  need "^	$d-dev\$"
  sed -i -e "/^	$d-dev\$/d" $tmp
done
sed -i \
  -e 's/^depends="gsettings-desktop-schemas dbus:org.freedesktop.Secrets"$/depends="gsettings-desktop-schemas"/' \
  -e 's/^triggers="\$_pkgname\.trigger=/triggers="$pkgname.trigger=/' \
  -e '/^	gvfs\.initd$/d' -e '/^[0-9a-f]\{128\}  gvfs\.initd$/d' -e '/^	install -Dm755 "\$srcdir"\/gvfs\.initd /d' \
  -e 's#^		-Dsystemduserunitdir=.* \\$#		-Dsystemduserunitdir=no \\#' $tmp
need '^		-Dgoogle=false \\$'
OPTS=$(for o in onedrive goa keyring gcr afc cdda dnssd fuse gphoto2 mtp nfs smb; do printf '\t\t-D%s=false \\\n' $o; done)
OPTS="$OPTS" awk '{print} /^\t\t-Dgoogle=false \\$/ {print ENVIRON["OPTS"]}' $tmp > $tmp.2 && mv $tmp.2 $tmp
CHECK=$(cat <<'X'
	# WebDAV is Alpine's gvfs-dav
	rm -f "$pkgdir"/usr/libexec/gvfs/gvfsd-dav "$pkgdir"/usr/share/gvfs/mounts/dav.mount "$pkgdir"/usr/share/gvfs/mounts/dav+sd.mount
	local f
	for f in gvfsd-trash gvfsd-sftp gvfs-udisks2-volume-monitor; do
		[ -x "$pkgdir"/usr/libexec/gvfs/$f ] || { error "$f was not built"; return 1; }
	done
	for f in gvfsd-onedrive gvfsd-google gvfs-goa-volume-monitor; do
		[ ! -e "$pkgdir"/usr/libexec/gvfs/$f ] || { error "$f must not be built"; return 1; }
	done
X
)
CHECK="$CHECK" awk '{print} /^\tDESTDIR="\$pkgdir" meson install / {print ENVIRON["CHECK"]}' $tmp > $tmp.2 && mv $tmp.2 $tmp
# came in with the -dev packages that are gone
need '^makedepends="$'
! grep -q '^	dbus-dev$' $tmp && sed -i 's/^makedepends="$/&\n	dbus-dev/' $tmp
set_arch
add_desc "LeandrOS: without online accounts and password store"
need '^depends="gsettings-desktop-schemas"$' '^triggers="\$pkgname\.trigger=' '^subpackages="\$pkgname-lang"$' '-Dsystemduserunitdir=no' \
  '-Dkeyring=false' 'gvfsd-dav' '^source="$'
! grep -q 'initd\|amove\|install_if\|gnome-online-accounts\|msgraph\|libsecret\|freedesktop.Secrets\|-dbg\|-openrc' $tmp || \
  { echo "delta.sh: leftover Alpine packaging" >&2; exit 1; }
cat $tmp
