#!/bin/sh
# ci/build.sh <pkg> -- runs INSIDE alpine:edge with the repo mounted at /w.
# Builds leandros/<pkg> with abuild and leaves the signed packages in /w/out/<arch>/ and sources in /w/out/distfiles/.
# Signing key: $ABUILD_PRIVKEY (PEM content) named $ABUILD_KEYNAME for the real publish build, else a throwaway key.
set -eu
PKG="${1:?usage: build.sh <pkg>}"
apk add -q alpine-sdk openssl
ARCH="$(apk --print-arch)"
grep -q "^arch=.*\\b$ARCH\\b" "/w/leandros/$PKG/APKBUILD" || { echo "$PKG does not build for $ARCH; skipping"; mkdir -p "/w/out/$ARCH"; echo "$PKG does not build for $ARCH" > "/w/out/$ARCH/SKIPPED-$PKG.txt"; chmod -R a+rX /w/out; exit 0; }
mkdir -p /root/.abuild
if [ -n "${ABUILD_PRIVKEY:-}" ]; then
  KEYNAME="${ABUILD_KEYNAME:?ABUILD_KEYNAME required with ABUILD_PRIVKEY}"
  (umask 077; printf '%s\n' "$ABUILD_PRIVKEY" > "/root/.abuild/$KEYNAME")
else
  KEYNAME="throwaway-$ARCH.rsa"
  (umask 077; openssl genrsa -out "/root/.abuild/$KEYNAME" 4096 2>/dev/null)
fi
openssl rsa -in "/root/.abuild/$KEYNAME" -pubout -out "/root/.abuild/$KEYNAME.pub" 2>/dev/null
cp "/root/.abuild/$KEYNAME.pub" "/etc/apk/keys/$KEYNAME.pub"
if [ -n "${ABUILD_PRIVKEY:-}" ]; then
  cmp "/root/.abuild/$KEYNAME.pub" "/w/keys/$KEYNAME.pub" || { echo "signing key does not match keys/$KEYNAME.pub"; exit 1; }
fi
cat > /root/.abuild/abuild.conf <<C
PACKAGER="forain <forain@users.noreply.github.com>"
PACKAGER_PRIVKEY="/root/.abuild/$KEYNAME"
REPODEST=/tmp/repo
SRCDEST=/tmp/src
C
mkdir -p /tmp/src /tmp/repo
# mame-leandros: a ccache kept between CI runs (actions/cache) so a build cut off by BUILD_TIMEOUT resumes where it stopped
if [ "$PKG" = mame-leandros ]; then
  apk add -q ccache
  mkdir -p /w/.ccache
  export CCACHE_DIR=/w/.ccache CCACHE_MAXSIZE=5G CCACHE_COMPRESS=1 CCACHE_BASEDIR=/w
  echo "USE_CCACHE=1" >> /root/.abuild/abuild.conf
fi
apk update -q
echo "alpine: $(cat /etc/alpine-release) arch=$ARCH abuild=$(apk info -v abuild) apk-tools=$(apk --version)"
cd "/w/leandros/$PKG"
export JOBS="$(nproc)"
# a group meta package depends on packages that only exist in the full repo (other CI jobs): no dependency installation
DEPS=""; grep -q '^_alpine_group=' APKBUILD && DEPS="-d"
if [ -n "${BUILD_TIMEOUT:-}" ]; then
  # the package is too big for one 6 h job on a cold ccache: stop abuild in time for the ccache save, the re-run finishes it
  timeout "$BUILD_TIMEOUT" abuild -F $DEPS -r || { rc=$?; [ "$rc" = 124 ] && echo "abuild stopped by BUILD_TIMEOUT=$BUILD_TIMEOUT: re-run the job, the ccache resumes it"; ccache -s || true; exit "$rc"; }
else
  abuild -F $DEPS -r
fi
[ "$PKG" != mame-leandros ] || ccache -s || true
# optional per-package smoke test (installs the just-built apks from /tmp/repo): ci/smoke/<pkg>.sh
if [ -f "/w/ci/smoke/$PKG.sh" ]; then echo "smoke: $PKG"; sh "/w/ci/smoke/$PKG.sh" /tmp/repo/leandros; fi
OUT="/w/out/$ARCH"; mkdir -p "$OUT" /w/out/distfiles
cp /tmp/repo/leandros/"$ARCH"/*.apk "$OUT/"
cp /tmp/src/* /w/out/distfiles/ 2>/dev/null || true
# format guard: apk v2 = gzip streams, first stream holds .SIGN.RSA.<key>
for f in "$OUT"/*.apk; do
  [ "$(head -c2 "$f" | od -An -tx1 | tr -d ' ')" = 1f8b ] || { echo "$f is not a gzip (v2) apk"; exit 1; }
  tar tzf "$f" 2>/dev/null | head -1 | grep -q "^\.SIGN\.RSA\.$KEYNAME\.pub$" || { echo "$f first member is not .SIGN.RSA.$KEYNAME.pub"; exit 1; }
done
ls -la "$OUT"
chmod -R a+rX /w/out
