#!/bin/sh
# smoke: users search the system database through the set-group-ID llocate, which shows them only what they could list
# themselves, and can't read the database in any other way; a delta adds and removes paths
set -eu
apk add -q --repository "$1" llocate
fail() { echo "$*"; exit 1; }
[ "$(stat -c '%U:%G %a' /usr/bin/llocate)" = "root:llocate 2755" ] || fail "llocate: $(ls -l /usr/bin/llocate)"
adduser -D llone; adduser -D lltwo
mkdir /home/llone/private /home/llone/public
touch /home/llone/private/smoke-hidden /home/llone/public/smoke-shown
chown -R llone /home/llone; chmod 755 /home/llone /home/llone/public; chmod 700 /home/llone/private
as() { u="$1"; shift; su "$u" -s /bin/sh -c "$*"; }
count() { as "$1" "locate -c $2" || true; }

updatedb
db=/var/lib/llocate/llocate.db
[ "$(stat -c '%U:%G %a' $db)" = "root:llocate 640" ] || fail "database: $(ls -l $db)"
[ "$(count llone smoke-hidden)" = 1 ] || fail "the owner doesn't find a private file"
[ "$(count lltwo smoke-hidden)" = 0 ] || fail "a private file is shown to another user"
[ "$(count lltwo smoke-shown)" = 1 ] || fail "a public file is not found"
! as lltwo "cat $db" >/dev/null 2>&1 || fail "the database is readable"
! as lltwo "llocate -d $db smoke-hidden" >/dev/null 2>&1 || fail "-d opens files with the group's privileges"
! as lltwo "LLOCATE_DB=$db llocate smoke-hidden" >/dev/null 2>&1 || fail "LLOCATE_DB shows a private file"

touch /home/llone/public/smoke-new /home/llone/private/smoke-secret; rm /home/llone/public/smoke-shown
updatedb -I
[ -f /run/llocate/delta.db ] || fail "no delta was written"
[ "$(count lltwo smoke-new)" = 1 ] || fail "a new file is not found"
[ "$(count lltwo smoke-secret)" = 0 ] || fail "the delta shows a private file"
[ "$(count lltwo smoke-shown)" = 0 ] || fail "a deleted file is still found"
echo "llocate: ok"
