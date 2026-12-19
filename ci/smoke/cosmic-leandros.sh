#!/bin/sh
# smoke: the meta package builds and pins every COSMIC member at an exact version (= Alpine's; ci/check-alpine-match.py compares with edge)
set -eu
deps=$(apk fetch -q --repository "$1" --stdout cosmic-leandros 2>/dev/null | tar xzO .PKGINFO | grep '^depend = ')
echo "$deps" | grep -q '^depend = cosmic-session=[0-9].*-r[0-9]' || { echo "meta lacks cosmic-session=<ver>"; exit 1; }
echo "$deps" | grep -q '^depend = cosmic-comp-leandros=[0-9].*-r[0-9]' || { echo "meta lacks cosmic-comp-leandros=<ver>"; exit 1; }
echo "$deps" | grep -v '=[0-9][^ ]*-r[0-9]' && { echo "unpinned dependency in meta"; exit 1; }
echo "$deps" | wc -l
