#!/bin/sh
# LeandrOS delta on Alpine's cosmic-greeter APKBUILD (stdin -> stdout). Packaging and build configuration, no source patch:
#  - wgpu renderer (GPU-only rule; Alpine's build is tiny-skia only), no default features except logind (login1 is served by
#    leandros-sysbus), as the m6 build did
#  - the greeter binary is installed as /usr/libexec/cosmic-greeter-login and NOT as /usr/bin/cosmic-greeter: cosmic-session spawns
#    "cosmic-greeter" as the lock screen, which locks, unlocks, exits 0 and restarts in a loop (ports/cosmic-greeter/README.md);
#    the greeter role is reached by running cosmic-greeter-login as the cosmic-greeter account (greeter-launch)
#  - no OpenRC/systemd service files, PAM file or install script (greetd, PAM and the account are LeandrOS glue)
set -eu
. "$DELTA_LIB"
cat > $tmp
sed -i \
  -e '/^install=/d' -e '/^subpackages=/d' \
  -e '/^	cosmic-greeter-daemon\.initd$/d' -e '/^	cosmic-greeter\.initd$/d' -e '/^	cosmic-greeter\.pam$/d' \
  -e '/^	systemd-enable-display-manager-alias\.patch$/d' \
  -e '/^[0-9a-f]\{128\}  \(cosmic-greeter-daemon\.initd\|cosmic-greeter\.initd\|cosmic-greeter\.pam\|systemd-enable-display-manager-alias\.patch\)$/d' \
  -e 's/^\(	cargo auditable build --release --frozen --all\)$/\1 --no-default-features --features cosmic-greeter\/logind/' $tmp
INS=$(cat <<'X'
	sed -i 's/^\(libcosmic = {.*features = \[\)$/\1 "wgpu",/' Cargo.toml
	grep -q '^libcosmic = {.*"wgpu",' Cargo.toml || { echo "could not enable libcosmic/wgpu" >&2; return 1; }
X
)
ins_prepare
# replace package()
awk -v new="$(cat <<'X'
package() {
	just rootdir="$pkgdir" install
	# not /usr/bin/cosmic-greeter: see the LeandrOS delta note in the recipe's delta.sh
	mkdir -p "$pkgdir"/usr/libexec
	mv "$pkgdir"/usr/bin/cosmic-greeter "$pkgdir"/usr/libexec/cosmic-greeter-login
}
X
)" '/^package\(\) \{$/ {print new; skip=1; next} skip && /^\}$/ {skip=0; next} !skip {print}' $tmp > $tmp.2 && mv $tmp.2 $tmp
set_arch
add_desc "LeandrOS: wgpu renderer, binary installed as cosmic-greeter-login"
need 'features cosmic-greeter/logind' 'libexec/cosmic-greeter-login' '^options="net !check"' '"wgpu"'
! grep -q 'initd\|\.pam\|^subpackages=\|^install=\|systemd-enable' $tmp || { echo "delta.sh: leftover service/pam/install/subpackage entries" >&2; exit 1; }
cat $tmp
