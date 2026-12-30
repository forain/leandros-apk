#!/bin/sh
# smoke: over Alpine's package, unix_chkpwd becomes setuid root and stays so when it is installed again, and with an
# /etc/shadow that only root may read a user can check the own password, and no other one's
set -eu
apk add -q linux-pam
apk add -q --repository "$1" linux-pam-leandros
apk fix -q --reinstall --repository "$1" linux-pam-leandros
[ "$(stat -c '%u:%g %a' /usr/sbin/unix_chkpwd)" = "0:0 4755" ] || { ls -ln /usr/sbin/unix_chkpwd; exit 1; }
apk info -P linux-pam-leandros | grep -q "^linux-pam=" || { echo "provides linux-pam= missing"; exit 1; }
adduser -D pamone; adduser -D pamtwo
echo "pamone:right one" | chpasswd 2>/dev/null; echo "pamtwo:right two" | chpasswd 2>/dev/null
chown 0:0 /etc/shadow; chmod 600 /etc/shadow
ask() { su pamone -s /bin/sh -c "printf '%s\\0' '$2' | /usr/sbin/unix_chkpwd $1 nonull"; }
ask pamone "right one" || { echo "the right password was refused"; exit 1; }
! ask pamone "wrong" 2>/dev/null || { echo "a wrong password was accepted"; exit 1; }
! ask pamtwo "right two" 2>/dev/null || { echo "another user's password was checked"; exit 1; }
echo "linux-pam-leandros: ok"
