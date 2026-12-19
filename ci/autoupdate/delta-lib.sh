# sourced by leandros/*/delta.sh. LeandrOS deltas on Alpine's APKBUILD (stdin -> stdout); fail loudly when Alpine's text moved.
# need <pattern>...   : every pattern must match the filtered text (checked after the edits)
# ins_prepare         : insert $INS (tab-indented lines) after "default_prepare" in prepare()
# set_arch            : arch="aarch64 x86_64" (we build no other arch)
tmp=/tmp/delta.$$
trap 'rm -f $tmp $tmp.2' EXIT
need() { for pat in "$@"; do grep -q -e "$pat" $tmp || { echo "delta.sh: Alpine APKBUILD changed, no match for $pat" >&2; exit 1; }; done; }
ins_prepare() { INS="$INS" awk '{print} /^\tdefault_prepare$/ {print ENVIRON["INS"]}' $tmp > $tmp.2 && mv $tmp.2 $tmp; }
set_arch() { sed -i -e 's/^arch="aarch64 loongarch64 x86_64"$/arch="aarch64 x86_64"/' $tmp; need '^arch="aarch64 x86_64"$'; }
add_desc() { sed -i -e "s/^pkgdesc=\"\\(.*\\)\"\$/pkgdesc=\"\\1 ($1)\"/" $tmp; need '^pkgdesc=.*LeandrOS'; }
