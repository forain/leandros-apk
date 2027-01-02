#!/bin/sh
# ci/plan.sh [list of packages] < changed-files -- prints the packages to build, one per line.
#   leandros/<pkg>/*, ci/smoke/<pkg>.sh   that package
#   build and publish machinery, keys/    only $CANARY: shows that building, signing and publishing still work. A rebuild of
#                                         the others would be thrown away, since published versions are immutable
#                                         (ci/publish.sh); run the workflow by hand with no package list to try them all.
#                                         Something must be built, too, for a change to reach the site (ci/withdrawn.txt).
#   anything else                         nothing (docs, autoupdate: tested by the job alpine-match)
# The line ALL stands for every package.
set -eu
CANARY=linux-pam-leandros   # small, on both arches, has a smoke test
all="${1:-$(ls leandros)}"
sel=""
while IFS= read -r f; do
  case "$f" in
    ALL) sel="$all"; break ;;
    leandros/*/*) p="${f#leandros/}"; sel="$sel ${p%%/*}" ;;
    ci/smoke/*.sh) p="${f#ci/smoke/}"; sel="$sel ${p%.sh}" ;;
    ci/build.sh|ci/publish.sh|ci/plan.sh|ci/ALPINE_DIGEST|ci/withdrawn.txt) sel="$sel $CANARY" ;;
    .github/workflows/build.yml|keys/*|SOURCES.md) sel="$sel $CANARY" ;;
  esac
done
# only packages that (still) exist, each once
for p in $all; do
  for s in $sel; do [ "$s" != "$p" ] || { echo "$p"; break; }; done
done
