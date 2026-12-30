#!/bin/sh
# LeandrOS delta on Alpine's linux-pam APKBUILD (stdin -> stdout): the owner and mode of unix_chkpwd.
# Alpine has it setgid shadow, for its /etc/shadow of root:shadow 0640. On LeandrOS that file is root:root 0600 and there is
# no group shadow, so the program could read nothing: no user could unlock the screen or use su. Setuid root instead, as in
# Fedora; it checks only the caller's own password. The code is unchanged. Headers, manuals and the systemd unit
# stay Alpine's (subpackages dropped). Stripped here: abuild strips by writing into the finished file, and a kernel clears the
# setuid bit then for the root of a rootless container.
set -eu
. "$DELTA_LIB"
cat > $tmp
need '^subpackages="' '^options="suid !check"$' '^	chgrp shadow "\$pkgdir"/usr/sbin/unix_chkpwd \\$' '^		&& chmod g+s "\$pkgdir"/usr/sbin/unix_chkpwd$' '^manual() {$'
sed -i -e '/^subpackages="/d' \
	-e '/^manual() {$/,/^}$/d' \
	-e 's/^options="suid !check"$/options="suid !check !strip"/' \
	-e 's/^	# make "unix_chkpwd" shadow group and enable g+s$/	# LeandrOS: \/etc\/shadow is root:root 0600/' \
	-e 's/^	chgrp shadow \("\$pkgdir".*\) \\$/	chown root:root \1/' \
	-e '/^		&& chmod g+s /d' $tmp
INS=$(cat <<'X'
	chmod 4755 "$pkgdir"/usr/sbin/unix_chkpwd
X
)
PRE=$(cat <<'X'
	# in Alpine's -dev, -doc, -manual and -systemd packages
	rm -rf "$pkgdir"/usr/include "$pkgdir"/usr/lib/pkgconfig "$pkgdir"/usr/lib/systemd "$pkgdir"/usr/share/doc "$pkgdir"/usr/share/man
	rm -f "$pkgdir"/usr/lib/*.so
	scanelf --recursive --nobanner --etype ET_DYN,ET_EXEC --format %F "$pkgdir" | xargs strip

X
)
INS="$INS" PRE="$PRE" awk '/^	# LeandrOS: \/etc\/shadow/ {print ENVIRON["PRE"]} {print} /^	chown root:root / {print ENVIRON["INS"]}' $tmp > $tmp.2 && mv $tmp.2 $tmp
set_arch
add_desc "LeandrOS: unix_chkpwd is setuid root"
need '^	chown root:root "\$pkgdir"/usr/sbin/unix_chkpwd$' '^	chmod 4755 "\$pkgdir"/usr/sbin/unix_chkpwd$'
! grep -q 'shadow "\$pkgdir"\|g+s' $tmp || { echo "delta.sh: Alpine sets the group of unix_chkpwd in another way now" >&2; exit 1; }
cat $tmp
