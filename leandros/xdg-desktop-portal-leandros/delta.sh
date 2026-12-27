#!/bin/sh
# LeandrOS delta on Alpine's xdg-desktop-portal APKBUILD (stdin -> stdout), plus three patches.
# leandros-camera-loop-leave.patch:
#   the Camera portal destroyed its PipeWire GSource but never dropped its own reference, so pw_loop_leave() never ran and
#   pw_main_loop_destroy() freed the loop while the main thread still held its recursive mutex; musl keeps owner mutexes on the
#   robust list, so the next recursive lock wrote into the unmapped page and the portal died with SIGSEGV.
# leandros-request-disconnect-worker.patch (upstream a337e71, not in 1.22.2) and leandros-session-disconnect-worker.patch
#   (upstream cee90b6, in 1.22.2: drop it there): a client that left the bus made the main loop wait for the lock of every
#   request and session; with a permission dialog open that lock is held until the user answers, and the portal hung for all.
# Packaging: no document portal (FUSE, unused on LeandrOS), no OpenRC files, no -dbg/-dev/-systemd subpackages, no -Ddebug.
# (The earlier TEMP_FAILURE_RETRY patch is gone: it fixed 1.22.2 on musl; Alpine's 1.22.1 builds without it.)
set -eu
. "$DELTA_LIB"
cat > $tmp
awk '/^_document_portal(_openrc)?\(\) \{$/ {skip=1; next} skip && /^\}$/ {skip=0; next} !skip {print}' $tmp > $tmp.2 && mv $tmp.2 $tmp
# multi-line subpackages= block -> ours
awk '/^subpackages="$/ {skip=1; print "subpackages=\"$pkgname-doc $pkgname-lang\""; next} skip { if ($0 ~ /^\t?"$/) skip=0; next } {print}' $tmp > $tmp.2 && mv $tmp.2 $tmp
sed -i \
  -e '/^depends_dev=/d' -e '/^_depends_document_portal=/d' -e '/^	\$_depends_document_portal$/d' \
  -e '/^	xdg-desktop-portal\.initd$/d' -e '/^	xdg-document-portal\.initd$/d' -e '/^	xdg-permission-store\.initd$/d' \
  -e '/^[0-9a-f]\{128\}  \(xdg-desktop-portal\|xdg-document-portal\|xdg-permission-store\)\.initd$/d' \
  -e '/^		-Ddebug=true \\$/d' \
  -e '/install -Dm755 "\$srcdir"\/xdg-.*\.initd/d' \
  -e 's/^arch="all"$/arch="aarch64 x86_64"/' $tmp
INS2=$(cat <<'X'
	rm -f usr/libexec/xdg-document-portal
	rm -f usr/share/dbus-1/*/org.freedesktop.portal.Documents.* usr/share/dbus-1/*/org.freedesktop.portal.FileTransfer.*
X
)
INS2="$INS2" awk '{print} /^\tmv usr\/share\/pkgconfig usr\/lib\/$/ {print ENVIRON["INS2"]}' $tmp > $tmp.2 && mv $tmp.2 $tmp
add_desc "LeandrOS: Camera portal PipeWire loop-leave fix, no main-loop wait on client disconnect"
need '^arch="aarch64 x86_64"$' '^subpackages="\$pkgname-doc \$pkgname-lang"$' 'rm -f usr/libexec/xdg-document-portal' 'options="!check"'
! grep -q 'initd\|_document_portal\|Ddebug\|-openrc\|-systemd\|-dbg' $tmp || { echo "delta.sh: leftover Alpine packaging" >&2; exit 1; }
cat $tmp
