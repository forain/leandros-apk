#!/bin/sh
# LeandrOS delta on Alpine's cosmic-store APKBUILD (stdin -> stdout): enable the PackageKit backend (installs apps through
# leandros-sysbus PackageKit -> apk); Alpine's build has flatpak only. cosmic-launch/dbus: gpu::enumerate (switcheroo) needs it at 1.12 and
# the store crate only turns it on through desktop-systemd (systemd scope launching, not used). Build configuration only, no patch.
set -eu
. "$DELTA_LIB"
cat > $tmp
sed -i -e 's/^\(	cargo auditable build --release --frozen\)$/\1 --no-default-features --features dbus-config,desktop,cosmic-launch\/dbus,flatpak,logind,notify,packagekit,single-instance,wayland,wgpu,xdg-portal/' $tmp
set_arch
add_desc "LeandrOS: PackageKit backend enabled"
need 'frozen --no-default-features --features .*packagekit' '^options="net !check"'
cat $tmp
