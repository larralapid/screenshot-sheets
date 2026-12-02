#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
support="$HOME/Library/Application Support/Screenshot Sheets"
apps="$HOME/Applications"
mkdir -p "$support" "$apps"
stage=$(mktemp -d "$support/build.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
app="$stage/Screenshot Sheets.app"
runtime="$support/repository-runtime"
python="$runtime/bin/python"
existing="$apps/Screenshot Sheets.app/Contents/Resources/python-path.txt"
if [[ -f "$existing" ]]; then
  installed=$(cat "$existing")
  if [[ -x "$installed" ]] && "$installed" -c 'import PIL, pillow_heif, reportlab'; then
    python="$installed"
  fi
fi
if [[ "$python" == "$runtime/bin/python" ]]; then
  if [[ ! -x "$python" ]]; then
    python3 -m venv "$runtime"
  fi
  "$python" -m pip install -r requirements.txt
fi
/usr/bin/osacompile -o "$app" Screenshot-Sheets.applescript
cp sheets.py sources.py "$app/Contents/Resources/"
printf '%s\n' "$python" > "$app/Contents/Resources/python-path.txt"
/usr/libexec/PlistBuddy -c 'Set :CFBundleIdentifier local.screenshotsheets.archive' "$app/Contents/Info.plist"
/usr/libexec/PlistBuddy -c 'Delete :NSAppleEventsUsageDescription' "$app/Contents/Info.plist" 2>/dev/null || true
/usr/libexec/PlistBuddy -c 'Add :NSAppleEventsUsageDescription string Export selected screenshots from Photos.' "$app/Contents/Info.plist"
/usr/bin/codesign --force --sign - "$app"
if [[ -e "$apps/Screenshot Sheets.app" ]]; then
  backup=$(mktemp -d "$support/backup.XXXXXXXX")
  mv "$apps/Screenshot Sheets.app" "$backup/"
  if ! mv "$app" "$apps/"; then
    mv "$backup/Screenshot Sheets.app" "$apps/"
    exit 1
  fi
else
  mv "$app" "$apps/"
fi
printf 'Installed %s\n' "$apps/Screenshot Sheets.app"
