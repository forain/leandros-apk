#!/bin/sh
# LeandrOS delta on Alpine's cosmic-notifications APKBUILD (stdin -> stdout): enable libcosmic's wgpu renderer (GPU-only rule;
# Alpine's build is tiny-skia only). Build configuration only, no source patch.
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
add_desc "LeandrOS: wgpu renderer enabled"
need '^	default_prepare$' 'libcosmic/wgpu' '^options="net !check"'
cat $tmp
