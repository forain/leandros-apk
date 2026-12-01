# Source availability

The packages in this repository are built from the recipes (APKBUILD files and patches) in
https://github.com/forain/leandros-apk under `leandros/<package>/`. The recipes themselves are MIT licensed
(see LICENSE); the packaged software keeps its own license (see each APKBUILD `license=`).

Binary packages may be GPL licensed (for example `rpi-ffmpeg` is built with `--enable-gpl --enable-version3`).
The complete corresponding source of every published package is available:

- the exact upstream source tarball named in each APKBUILD `source=` line (commit-pinned, sha512 in `sha512sums=`);
- an archive copy of every such tarball in the Release `distfiles` of this repository:
  https://github.com/forain/leandros-apk/releases/tag/distfiles
- the build recipe and patches at the commit that produced the package (this repository's git history).

For any question or source request open an issue at https://github.com/forain/leandros-apk/issues.
