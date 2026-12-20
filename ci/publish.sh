#!/bin/sh
# ci/publish.sh -- runs INSIDE alpine:edge, repo mounted at /w, new packages in /w/in/<arch>/*.apk.
# Merges them with the live tree ($PAGES_URL), prunes to the newest 3 versions per package, writes a signed
# APKINDEX.tar.gz per arch and assembles the static site in /w/site. Needs ABUILD_PRIVKEY + ABUILD_KEYNAME.
# Retention: newest $KEEP versions per package PLUS every version pinned by the main repo's ports/alpine/*.lock
# PLUS anything built in the last $KEEP_DAYS days. If the locks cannot be fetched nothing is pruned.
# PUBLISH_DRY=1 prints the prune list and exits without signing (no key needed). GITHUB_SHA is recorded in
# site/published-commit.txt so the build plan can diff against what is actually published.
set -eu
: "${PAGES_URL:?}"
if [ -z "${PUBLISH_DRY:-}" ]; then : "${ABUILD_PRIVKEY:?}" "${ABUILD_KEYNAME:?}"; fi
KEEP=3
KEEP_DAYS=30
LOCK_URL=${LOCK_URL:-https://raw.githubusercontent.com/forain/leandros/main/ports/alpine}
apk add -q alpine-sdk curl openssl
mkdir -p /root/.abuild /etc/apk/keys
if [ -z "${PUBLISH_DRY:-}" ]; then
  (umask 077; printf '%s\n' "$ABUILD_PRIVKEY" > "/root/.abuild/$ABUILD_KEYNAME")
fi
cp /w/keys/*.pub /etc/apk/keys/
PINNED=/tmp/pinned.txt; : > "$PINNED"; LOCKS_OK=1
for l in x86_64 aarch64; do
  if curl -fsSL "$LOCK_URL/$l.lock" -o /tmp/l.lock; then
    awk '$1=="pkg" && $4=="leandros"{print $2"-"$3".apk"}' /tmp/l.lock >> "$PINNED"
  else echo "cannot fetch $l.lock: pruning disabled"; LOCKS_OK=0; fi
done
sort -u -o "$PINNED" "$PINNED"; echo "pinned by main locks: $(wc -l < "$PINNED")"
NOW=$(date +%s)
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
  # withdrawn builds (ci/withdrawn.txt) are never served, whether live or freshly built
  if [ -f /w/ci/withdrawn.txt ]; then grep -v '^[[:space:]]*#' /w/ci/withdrawn.txt | while read -r f; do [ -z "$f" ] || { [ ! -e "$D/$f" ] || echo "withdrawn $f"; rm -f "$D/$f"; }; done; fi
  cd "$D"
  # prune: newest $KEEP versions per package, minus pinned (main locks) and recent (< $KEEP_DAYS days) ones
  apk index -q -o /tmp/unsigned.tar.gz ./*.apk
  if [ "$LOCKS_OK" = 1 ]; then
    tar xzOf /tmp/unsigned.tar.gz APKINDEX | awk '/^P:/{p=substr($0,3)} /^V:/{v=substr($0,3)} /^t:/{t=substr($0,3)} /^$/{if(p!="")print p, v, (t==""?0:t); p="";v="";t=""}' | sort -k1,1 -k2,2V |
      awk -v keep=$KEEP -v now=$NOW -v days=$KEEP_DAYS '{n[$1]++; v[$1,n[$1]]=$2; t[$1,n[$1]]=$3} END{for(p in n) for(i=1;i<=n[p]-keep;i++) if (now-t[p,i] > days*86400) print p"-"v[p,i]".apk"}' |
      while read -r f; do
        if grep -qxF "$f" "$PINNED"; then echo "kept (pinned by main) $f"; else rm -f "$f"; echo "pruned $f"; fi
      done
  fi
  [ -z "${PUBLISH_DRY:-}" ] || { cd /w; continue; }
  apk index -q -o APKINDEX.tar.gz ./*.apk
  abuild-sign -k "/root/.abuild/$ABUILD_KEYNAME" APKINDEX.tar.gz
  tar tzf APKINDEX.tar.gz | head -1
  cd /w
done
[ -z "${PUBLISH_DRY:-}" ] || { echo "dry run: stopping before signing"; exit 0; }
cp /w/keys/*.pub /w/site/keys/
echo "${GITHUB_SHA:?}" > /w/site/published-commit.txt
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
