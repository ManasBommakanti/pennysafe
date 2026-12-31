#!/bin/bash
# Add Pennysafe and Stop Pennysafe to your Applications folder, so you can start the Docker version with a click.
#
#   mac/install-app.sh
#
# Run it again if you move the project folder. To remove the apps, drag them to the Trash.
set -euo pipefail
cd "$(dirname "$0")"
[ "$(uname)" = Darwin ] || { echo "This only works on a Mac." >&2; exit 1; }

APPS="$HOME/Applications"
MARKER="Contents/Resources/made-by-pennysafe"  # so we only ever replace apps this script made
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

# Text as an AppleScript string.
quoted() {
  local text=${1//\\/\\\\}
  printf '"%s"' "${text//\"/\\\"}"
}

install() { # name icon script
  local app="$APPS/$1.app" new="$TMP/$1.app"
  if [ -e "$app" ] && [ ! -e "$app/$MARKER" ]; then
    echo "There's already a different app at $app, so it was left alone." >&2
    return 1
  fi
  osacompile -o "$new" -e "$3" 2>"$TMP/errors" || { cat "$TMP/errors" >&2; return 1; }
  cp "icons/$2.icns" "$new/Contents/Resources/applet.icns"
  # osacompile also adds the default icon in Assets.car, which macOS would show instead of ours.
  rm -f "$new/Contents/Resources/Assets.car"
  /usr/libexec/PlistBuddy -c "Delete :CFBundleIconName" "$new/Contents/Info.plist" 2>/dev/null || true
  touch "$new/$MARKER"
  codesign --force --sign - "$new" >/dev/null 2>&1  # changing the icon breaks the local signature
  mkdir -p "$APPS"
  rm -rf "$app"
  mv "$new" "$app"
  echo "Added $app"
}

START=$(quoted "$PWD/start.sh")
LOG=$(quoted "$HOME/Library/Logs/Pennysafe.log")

install "Pennysafe" start "
display notification \"Starting… this can take a few minutes the first time.\" with title \"Pennysafe\"
try
  do shell script quoted form of $START & \" > \" & quoted form of $LOG & \" 2>&1\"
on error
  set details to do shell script \"tail -n 8 \" & quoted form of $LOG
  display dialog \"Pennysafe couldn't start.\" & return & return & details buttons {\"Open log\", \"OK\"} default button \"OK\" with icon caution with title \"Pennysafe\"
  if button returned of result is \"Open log\" then do shell script \"open -a Console \" & quoted form of $LOG
end try"

install "Stop Pennysafe" stop "
try
  do shell script quoted form of $START & \" stop > \" & quoted form of $LOG & \" 2>&1\"
  display notification \"Stopped. Your data is still in database/finance.db.\" with title \"Pennysafe\"
on error
  set details to do shell script \"tail -n 8 \" & quoted form of $LOG
  display dialog \"Pennysafe couldn't stop.\" & return & return & details buttons {\"OK\"} default button \"OK\" with icon caution with title \"Pennysafe\"
end try"
