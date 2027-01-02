#!/bin/sh
# ci/publish.sh -- runs INSIDE alpine:edge, repo mounted at /w, new packages in /w/in/<arch>/*.apk.
# Merges them with the live tree ($PAGES_URL), prunes old versions, writes a signed
# APKINDEX.tar.gz per arch and assembles the static site in /w/site. Needs ABUILD_PRIVKEY + ABUILD_KEYNAME.
# Retention: newest $KEEP versions per package PLUS every version that a ports/alpine/*lock file of the main repo pinned
# at any time in the last $PIN_DAYS days, so that those commits can still be built. If the locks cannot be fetched
# nothing is pruned.
# PUBLISH_DRY=1 prints the prune list and exits without signing (no key needed). GITHUB_SHA is recorded in
# site/published-commit.txt so the build plan can diff against what is actually published.
set -euo pipefail
: "${PAGES_URL:?}"
if [ -z "${PUBLISH_DRY:-}" ]; then : "${ABUILD_PRIVKEY:?}" "${ABUILD_KEYNAME:?}"; fi
KEEP=1
PIN_DAYS=30
MAX_MB=900   # GitHub Pages allows 1 GB
MAIN_REPO=${MAIN_REPO:-https://github.com/forain/leandros}
apk add -q alpine-sdk coreutils curl git openssl   # coreutils: busybox sort has no version order
mkdir -p /root/.abuild /etc/apk/keys
if [ -z "${PUBLISH_DRY:-}" ]; then
  (umask 077; printf '%s\n' "$ABUILD_PRIVKEY" > "/root/.abuild/$ABUILD_KEYNAME")
fi
cp /w/keys/*.pub /etc/apk/keys/
PINNED=/tmp/pinned.txt; : > "$PINNED"; LOCKS_OK=0
pins() { awk '$1=="pkg" && $4=="leandros"{print $2"-"$3".apk"}' >> "$PINNED"; }
M=/tmp/main.git; rm -rf "$M"
if git clone -q --bare --filter=blob:none --single-branch --branch main "$MAIN_REPO" "$M"; then
  # the locks of today, and each version of a lock that a commit of the last $PIN_DAYS days made or replaced
  { git -C "$M" ls-tree main ports/alpine/ | awk '$4 ~ /lock$/{print $3}'
    git -C "$M" log -m --since="$PIN_DAYS days ago" --format= --raw --no-abbrev main -- 'ports/alpine/*lock' | awk '{print $3; print $4}'
  } | grep -v '^0*$' | sort -u > /tmp/blobs.txt
  LOCKS_OK=1
  while read -r b; do git -C "$M" cat-file blob "$b" > /tmp/l.lock || { LOCKS_OK=0; break; }; pins < /tmp/l.lock; done < /tmp/blobs.txt
fi
[ -s "$PINNED" ] || LOCKS_OK=0
[ "$LOCKS_OK" = 1 ] || echo "cannot read the locks of the main repo: pruning disabled"
sort -u -o "$PINNED" "$PINNED"; echo "pinned by main locks in the last $PIN_DAYS days: $(wc -l < "$PINNED")"
# Pages answers some requests with a 503: try again (--retry covers timeouts, 408, 429 and 5xx)
fetch() { curl -sSL --retry 6 --retry-connrefused --retry-max-time 300 "$@"; }
rm -rf /w/site; mkdir -p /w/site/keys
for a in $(ls /w/in | grep -v '^distfiles$'); do
  D="/w/site/edge/leandros/$a"; mkdir -p "$D"
  # live tree: every package listed in the current index. Only a 404 means that there is none yet: after any other error the
  # site would be replaced by the new packages alone
  code=$(fetch -w '%{http_code}' -o /tmp/live.tar.gz "$PAGES_URL/edge/leandros/$a/APKINDEX.tar.gz") || true
  case "$code" in
    200)
      tar xzOf /tmp/live.tar.gz APKINDEX | awk '/^P:/{p=substr($0,3)} /^V:/{print p"-"substr($0,3)".apk"}' | while read -r f; do
        fetch -f -o "$D/$f" "$PAGES_URL/edge/leandros/$a/$f"
      done ;;
    404) echo "no live index for $a: starting a new one" ;;
    *) echo "cannot read the live index for $a (HTTP $code): nothing is published"; exit 1 ;;
  esac
  # a published name-version is immutable (LeandrOS locks pin its sha256; CI rebuilds every package on every push and the
  # rebuild is not bit-identical): keep the live file, add only versions that are not published yet
  # an arch with no new packages (SKIPPED marker) just keeps its live files; the glob guard below tolerates no match
  # -dbg packages stay off Pages (size cap); the distfiles job uploads them to a Release
  for f in /w/in/"$a"/*.apk; do [ -f "$f" ] || continue; case "$(basename "$f")" in *-dbg-*) continue ;; esac; [ -e "$D/$(basename "$f")" ] || cp "$f" "$D/"; done
  # withdrawn builds (ci/withdrawn.txt) are never served, whether live or freshly built
  if [ -f /w/ci/withdrawn.txt ]; then grep -v '^[[:space:]]*#' /w/ci/withdrawn.txt | while read -r f; do [ -z "$f" ] || { [ ! -e "$D/$f" ] || echo "withdrawn $f"; rm -f "$D/$f"; }; done; fi
  cd "$D"
  # prune: all but the newest $KEEP versions per package, minus the pinned ones
  apk index -q -o /tmp/unsigned.tar.gz ./*.apk
  if [ "$LOCKS_OK" = 1 ]; then
    tar xzOf /tmp/unsigned.tar.gz APKINDEX | awk '/^P:/{p=substr($0,3)} /^V:/{v=substr($0,3)} /^$/{if(p!="")print p, v; p="";v=""}' | sort -k1,1 -k2,2V |
      awk -v keep=$KEEP '{n[$1]++; v[$1,n[$1]]=$2;} END{for(p in n) for(i=1;i<=n[p]-keep;i++) print p"-"v[p,i]".apk"}' |
      while read -r f; do
        if grep -qxF "$f" "$PINNED"; then echo "kept (pinned by main) $f"; else rm -f "$f"; echo "pruned $f"; fi
      done
  fi
  [ -z "${PUBLISH_DRY:-}" ] || { cd /w; continue; }
  apk index -q -o APKINDEX.tar.gz ./*.apk
  abuild-sign -k "/root/.abuild/$ABUILD_KEYNAME" APKINDEX.tar.gz
  tar tzf APKINDEX.tar.gz | sed -n 1p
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
[ "$SIZE" -lt "$MAX_MB" ] || { echo "site over $MAX_MB MB"; exit 1; }
chmod -R a+rX /w/site
