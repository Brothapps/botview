#!/bin/sh
# Agent tools run this before every command, so Python only starts when the command may be a build.
# Exit code 2 sends the command back. Any fault lets it through.
t="$(dirname "$0")/turns.py"; i=$(cat)
case "$i" in
  *gradle*|*xcodebuild*|*eas*|*expo*|*swift*|*flutter*|*fastlane*|*publish*|*release*|*build*|*ota*|*.sh*)
    [ -f "$t" ] && { printf '%s' "$i" | /usr/bin/python3 "$t" hook; [ $? = 2 ] && exit 2; } ;;
esac
exit 0
