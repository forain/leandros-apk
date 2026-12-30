#!/bin/sh
# LeandrOS delta on Alpine's cosmic-comp APKBUILD (stdin -> stdout). Fails if Alpine's text no longer matches.
set -eu
sed \
  -e 's/^arch="aarch64 loongarch64 x86_64"$/arch="aarch64 x86_64"/' \
  -e 's/^options="net"  # fetch dependencies$/options="net !check"  # fetch dependencies; no tests for the patched build/' \
  -e 's/cargo auditable build --release --frozen$/cargo auditable build --release --frozen --no-default-features/' \
  -e 's/^pkgdesc="\(.*\)"$/pkgdesc="\1 (LeandrOS patches, no systemd\/logind features)"/' |
tee /tmp/delta.$$ >/dev/null
for pat in '^arch="aarch64 x86_64"$' '^options="net !check"' 'frozen --no-default-features$' '^pkgdesc=.*LeandrOS'; do
  grep -q "$pat" /tmp/delta.$$ || { echo "delta.sh: Alpine APKBUILD changed, no match for $pat" >&2; rm -f /tmp/delta.$$; exit 1; }
done
# smithay is a git dependency of cargo: build a patched copy of the exact commit in Cargo.lock.
dir=$(dirname "$0")
smithay=""; sums=""
for p in "$dir"/smithay-*.diff; do
  f=${p##*/}
  smithay="$smithay	$f
"
  sums="$sums$(sha512sum < "$p" | cut -d' ' -f1)  $f
"
done
export smithay sums
awk '
  /^source="$/ { s = 1 }
  /^sha512sums="$/ { s = 2 }
  /^"$/ && s { printf "%s", (s == 1 ? ENVIRON["smithay"] : ENVIRON["sums"]); s = 0 }
  { print }
  /^\tcargo fetch --target="\$CHOST" --locked$/ {
    print "\t# LeandrOS: smithay with our patches, from the commit named in Cargo.lock"
    print "\tlocal rev=\"$(sed -n \"s|^source = \\\"git+https://github.com/smithay/smithay.git?rev=\\([0-9a-f]*\\)#.*|\\1|p\" Cargo.lock)\""
    print "\tcp -r \"${CARGO_HOME:-$HOME/.cargo}\"/git/checkouts/smithay-*/\"$rev\" \"$srcdir\"/smithay"
    print "\tlocal p; for p in \"$srcdir\"/smithay-*.diff; do"
    print "\t\tpatch -d \"$srcdir\"/smithay -p1 -i \"$p\""
    print "\tdone"
    print "\tsed -i -e \"s|^smithay = { git = .*|smithay = { path = \\\"$srcdir/smithay\\\" }|\" Cargo.toml"
    print "\tsed -i -e \"\\|^source = \\\"git+https://github.com/smithay/smithay.git?rev=|d\" Cargo.lock"
    print "\tgrep -q \"^smithay = { path\" Cargo.toml"
    n++
  }
  END { if (n != 1) exit 1 }
' /tmp/delta.$$ > /tmp/delta.$$.2 || { echo "delta.sh: Alpine APKBUILD changed, no cargo fetch in prepare()" >&2; rm -f /tmp/delta.$$ /tmp/delta.$$.2; exit 1; }
cat /tmp/delta.$$.2; rm -f /tmp/delta.$$ /tmp/delta.$$.2
