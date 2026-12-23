#!/bin/sh
# LeandrOS delta on Alpine's cosmic-osd APKBUILD (stdin -> stdout): enable libcosmic's wgpu renderer (GPU-only rule;
# Alpine's build is tiny-skia only). 0001-polkit-dialog-own-text.patch: the password dialog shows what polkit-agent-helper-1
# says the password is for, not the text of the calling program, and one dialog at a time.
set -eu
. "$DELTA_LIB"
cat > $tmp
INS=$(cat <<'X'
	sed -i 's/^\(libcosmic = {.*features = \[\)$/\1 "wgpu",/' Cargo.toml
	grep -q '^libcosmic = {.*"wgpu",' Cargo.toml || { echo "could not enable libcosmic/wgpu" >&2; return 1; }
X
)
ins_prepare
set_arch
add_desc "LeandrOS: wgpu renderer enabled, password dialog with its own text"
need '0001-polkit-dialog-own-text.patch$' '^	default_prepare$' 'libcosmic/wgpu' '^options="net !check"'
cat $tmp
