#!/bin/bash
# Compila «Botview.app» a dist/. L'app porta el recol·lector i la lletra a dins: no necessita Python ni internet.
set -euo pipefail
cd "$(dirname "$0")"
OUT="dist/Botview.app"
WORK=".build"
mkdir -p "$WORK/AppIcon.iconset"

if [ ! -x "$WORK/venv/bin/pyinstaller" ]; then
  python3 -m venv "$WORK/venv"
  "$WORK/venv/bin/pip" install --quiet --disable-pip-version-check pyinstaller
fi
# cada peça es refà només si ha canviat
( [ "$WORK/dist/collector/collector" -nt collector.py ] && [ "$WORK/dist/collector/collector" -nt turns.py ] || "$WORK/venv/bin/pyinstaller" --noconfirm --onedir --name collector --log-level ERROR \
  --distpath "$WORK/dist" --workpath "$WORK/pyi" --specpath "$WORK" collector.py ) &
( [ "$WORK/Botview" -nt Sources/main.swift ] || xcrun swiftc -O -swift-version 5 -target arm64-apple-macos15.0 Sources/main.swift -o "$WORK/Botview" ) &
( [ "$WORK/AppIcon.icns" -nt tools/icon.swift ] || { xcrun swiftc tools/icon.swift -o "$WORK/icon" && "$WORK/icon" "$WORK/AppIcon.iconset" && iconutil -c icns "$WORK/AppIcon.iconset" -o "$WORK/AppIcon.icns"; } ) &
( [ -s "$WORK/font.css" ] || python3 tools/font.py "$WORK/font.css" ) &
for job in $(jobs -p); do wait "$job"; done

rm -rf "$OUT"
mkdir -p "$OUT/Contents/MacOS" "$OUT/Contents/Resources"
cp "$WORK/Botview" "$OUT/Contents/MacOS/Botview"
cp "$WORK/AppIcon.icns" "$OUT/Contents/Resources/"
cp -R Sources/Resources/*.lproj "$OUT/Contents/Resources/"
cp -R "$WORK/dist/collector" "$OUT/Contents/Resources/collector"
mkdir "$OUT/Contents/Resources/turns"; cp turns.py turns-hook.sh collector.py "$OUT/Contents/Resources/turns/"
python3 tools/font.py --inline "$WORK/font.css" index.html "$OUT/Contents/Resources/index.html"
cat > "$OUT/Contents/Info.plist" <<'PLIST'
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>app.panorama.botview</string>
<key>CFBundleName</key><string>Botview</string>
<key>CFBundleDisplayName</key><string>Botview</string>
<key>CFBundleExecutable</key><string>Botview</string>
<key>CFBundleIconFile</key><string>AppIcon</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>1.0.5</string>
<key>CFBundleVersion</key><string>1</string>
<key>CFBundleDevelopmentRegion</key><string>en</string>
<key>CFBundleLocalizations</key><array><string>en</string><string>ca</string><string>es</string><string>fr</string><string>de</string><string>ja</string></array>
<key>LSMinimumSystemVersion</key><string>15.0</string>
<key>NSHighResolutionCapable</key><true/>
<key>NSAppleEventsUsageDescription</key><string>To bring the terminal tab of the agent that is waiting for you to the front.</string>
<key>LSApplicationCategoryType</key><string>public.app-category.developer-tools</string>
</dict></plist>
PLIST
codesign --force --deep --sign - "$OUT"
codesign --verify --deep --strict "$OUT"
rm -f "dist/Botview.zip"; ditto -c -k --keepParent "$OUT" "dist/Botview.zip"
du -sh "$OUT"
