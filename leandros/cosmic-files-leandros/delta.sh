#!/bin/sh
# LeandrOS delta on Alpine's cosmic-files APKBUILD (stdin -> stdout): the cosmic-files-applet (desktop icons layer) is built
# without the wgpu feature in Alpine (tiny-skia only); enable it (GPU-only rule). The main binary already has wgpu by default.
set -eu
. "$DELTA_LIB"
cat > $tmp
INS=$(cat <<'X'
	sed -i 's/"desktop-applet"\]/"desktop-applet", "wgpu"]/' cosmic-files-applet/Cargo.toml
	grep -q '"desktop-applet", "wgpu"\]' cosmic-files-applet/Cargo.toml || { echo "could not enable wgpu in the applet" >&2; return 1; }
X
)
ins_prepare
set_arch
add_desc "LeandrOS: wgpu renderer in cosmic-files-applet"
need '^	default_prepare$' 'package cosmic-files-applet' '^options="net !check"'
cat $tmp
