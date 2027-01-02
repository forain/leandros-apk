#!/bin/sh
# Tests of ci/plan.sh.
set -eu
cd "$(dirname "$0")/.."
all="a-leandros linux-pam-leandros mame-leandros mame"
t() { # <expected> <changed file>...
  want="$1"; shift
  got=$(printf '%s\n' "$@" | sh ci/plan.sh "$all" | tr '\n' ' ')
  [ "$got" = "$want" ] || { echo "plan for '$*': got '$got', expected '$want'"; exit 1; }
}
t "" ""
t "" README.md ci/autoupdate/bump.py ci/alpine-match.exempt .github/workflows/autoupdate.yml .github/dependabot.yml
t "a-leandros " leandros/a-leandros/APKBUILD leandros/a-leandros/src/x.tar.gz
t "mame " leandros/mame/APKBUILD
t "mame-leandros " ci/smoke/mame-leandros.sh
t "a-leandros mame-leandros " leandros/mame-leandros/0001.patch ci/smoke/a-leandros.sh
t "linux-pam-leandros " ci/build.sh .github/workflows/build.yml
t "linux-pam-leandros " ci/withdrawn.txt
t "a-leandros linux-pam-leandros " ci/ALPINE_DIGEST leandros/a-leandros/APKBUILD
t "" leandros/removed/APKBUILD
t "$all " ALL
[ -d leandros/linux-pam-leandros ] || { echo "the canary of ci/plan.sh does not exist"; exit 1; }
echo "plan: ok"
