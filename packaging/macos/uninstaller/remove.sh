#!/bin/sh
APP=/Applications/gemcue.app
LINK=/usr/local/bin/gemcue
user=$1 lang=$2 out=$3
uid=$(id -u "$user") || exit 1
[ -d "$APP" ] || exit 1
as_user() { launchctl asuser "$uid" sudo -H -u "$user" env GEMCUE_LANG="$lang" "$@"; }

as_user /bin/sh -c '"$0" connect --remove --json >"$1" 2>/dev/null' "$APP/Contents/MacOS/gemcue" "$out"
as_user /bin/sh -c '"$0" _owned >"$1" 2>/dev/null' "$APP/Contents/MacOS/gemcue" "$out.data"
as_user "$APP/Contents/MacOS/gemcue-menu" --forget-login >/dev/null 2>&1
as_user tccutil reset Accessibility com.shiyulab.gemcue >/dev/null 2>&1
pids=$(lsof -t -a -d txt -u "$uid" "$APP/Contents/MacOS/gemcue" "$APP/Contents/MacOS/gemcue-menu" 2>/dev/null)
for p in $pids; do kill "$p" 2>/dev/null; done
for i in 1 2 3 4 5 6; do
  alive=
  for p in $pids; do kill -0 "$p" 2>/dev/null && alive=1; done
  [ -n "$alive" ] || break
  sleep 0.5
done
case "$(readlink "$LINK" 2>/dev/null)" in "$APP"/*) rm -f "$LINK" ;; esac
rm -rf "$APP"
pkgutil --forget com.shiyulab.gemcue >/dev/null 2>&1
[ ! -e "$APP" ]
