#!/bin/sh
# ci/publish.sh -- runs INSIDE alpine:edge, repo mounted at /w, new packages in /w/in/<arch>/*.apk.
# Merges them with the live tree ($PAGES_URL), prunes to the newest 3 versions per package, writes a signed
# APKINDEX.tar.gz per arch and assembles the static site in /w/site. Needs ABUILD_PRIVKEY + ABUILD_KEYNAME.
set -eu
: "${ABUILD_PRIVKEY:?}" "${ABUILD_KEYNAME:?}" "${PAGES_URL:?}"
KEEP=3
apk add -q alpine-sdk curl openssl
mkdir -p /root/.abuild /etc/apk/keys
(umask 077; printf '%s\n' "$ABUILD_PRIVKEY" > "/root/.abuild/$ABUILD_KEYNAME")
cp "/w/keys/$ABUILD_KEYNAME.pub" "/etc/apk/keys/"
rm -rf /w/site; mkdir -p /w/site/keys
for a in $(ls /w/in | grep -v '^distfiles$'); do
  D="/w/site/edge/leandros/$a"; mkdir -p "$D"
  # live tree: every package listed in the current index
  if curl -fsSL -o /tmp/live.tar.gz "$PAGES_URL/edge/leandros/$a/APKINDEX.tar.gz"; then
    tar xzOf /tmp/live.tar.gz APKINDEX | awk '/^P:/{p=substr($0,3)} /^V:/{print p"-"substr($0,3)".apk"}' | while read -r f; do
      curl -fsSL -o "$D/$f" "$PAGES_URL/edge/leandros/$a/$f"
    done
  fi
  # a published name-version is immutable (LeandrOS locks pin its sha256; CI rebuilds every package on every push and the
  # rebuild is not bit-identical): keep the live file, add only versions that are not published yet
  # an arch with no new packages (SKIPPED marker) just keeps its live files; the glob guard below tolerates no match
  # -dbg packages stay off Pages (size cap); the distfiles job uploads them to a Release
  for f in /w/in/"$a"/*.apk; do [ -f "$f" ] || continue; case "$(basename "$f")" in *-dbg-*) continue ;; esac; [ -e "$D/$(basename "$f")" ] || cp "$f" "$D/"; done
  cd "$D"
  # prune: newest $KEEP versions per package
  apk index -q -o /tmp/unsigned.tar.gz ./*.apk
  tar xzOf /tmp/unsigned.tar.gz APKINDEX | awk '/^P:/{p=substr($0,3)} /^V:/{print p" "substr($0,3)}' | sort -k1,1 -k2,2V |
    awk -v keep=$KEEP '{n[$1]++; v[$1,n[$1]]=$2} END{for(p in n) for(i=1;i<=n[p]-keep;i++) print p"-"v[p,i]".apk"}' | while read -r f; do rm -f "$f"; echo "pruned $f"; done
  apk index -q -o APKINDEX.tar.gz ./*.apk
  abuild-sign -k "/root/.abuild/$ABUILD_KEYNAME" APKINDEX.tar.gz
  tar tzf APKINDEX.tar.gz | head -1
  cd /w
done
cp /w/keys/*.pub /w/site/keys/
cp /w/SOURCES.md /w/site/
cat > /w/site/index.html <<H
<!doctype html><meta charset=utf-8><title>LeandrOS APK repository</title>
<h1>LeandrOS APK repository</h1>
<p>Repository line: <code>$PAGES_URL/edge/leandros</code>. Public keys: <a href="keys/">keys/</a>.
Source code: <a href="SOURCES.md">SOURCES.md</a>.</p>
H
ls /w/site/keys > /w/site/keys/index.txt
SIZE=$(du -sm /w/site | cut -f1); echo "site size: ${SIZE} MB"
[ "$SIZE" -lt 800 ] || { echo "site over 800 MB"; exit 1; }
chmod -R a+rX /w/site
