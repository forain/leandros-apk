#!/bin/sh
# ci/autoupdate/bump-in-alpine.sh -- runs INSIDE alpine:edge with the repo at /w; no GitHub token in here.
# env: HOST_UID/HOST_GID (chown the result back). Candidate in /w/.au/cand.json, result in /w/.au/bump.json.
set -eu
apk add -q alpine-sdk python3 git patch curl
# abuild -F checksum only needs the sources, but abuild refuses to start without a packager key
mkdir -p /root/.abuild /tmp/src
printf 'PACKAGER="forain <forain@users.noreply.github.com>"\nSRCDEST=/tmp/src\n' > /root/.abuild/abuild.conf
# unit tests incl. the apk vercmp cross-check (apk exists here)
python3 -I /w/ci/autoupdate/tests/test_vercmp.py && python3 -I /w/ci/autoupdate/tests/test_helpers.py && python3 -I /w/ci/autoupdate/tests/test_revision.py
cd /w
python3 -I /w/ci/autoupdate/bump.py /w/.au/cand.json /w/.au/bump.json
