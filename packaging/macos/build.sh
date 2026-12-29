#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
ROOT=$(cd ../.. && pwd)
SRC=${PYSRC:-$(ls -d ~/.local/share/uv/python/cpython-3.13.*-macos-aarch64-none | sort -V | tail -1)}
MODE=${1:-local}; ID=-; PKG_ID=
if [ "$MODE" != local ]; then
  [ -f local.env ] && . ./local.env
  ID=${GEMCUE_SIGN_ID:?set it to your "Developer ID Application: ..." identity}
  PKG_ID=${GEMCUE_PKG_SIGN_ID:?set it to your "Developer ID Installer: ..." identity}
  [ "$MODE" = sign ] || PROFILE=${GEMCUE_NOTARY_PROFILE:?set it to the name used with notarytool store-credentials}
fi
if [ "$ID" = - ]; then HARD=(--timestamp=none); else HARD=(-o runtime --timestamp); fi
OUT=${OUT:-build}; APP=$OUT/gemcue.app; PY=$APP/Contents/Resources/python; LIB=$PY/lib/python3.13
VER=$("$SRC/bin/python3" -c "import tomllib;print(tomllib.load(open('$ROOT/pyproject.toml','rb'))['project']['version'])")

rm -rf "$OUT"; mkdir -p "$APP/Contents/MacOS" "$APP/Contents/Resources"
cp -R "$SRC" "$PY"
rm -f "$LIB/EXTERNALLY-MANAGED"
uv pip install -q --python "$PY/bin/python3" --no-cache "$ROOT"
find "$LIB/site-packages" -name direct_url.json -delete
sed -i '' '/direct_url\.json/d' "$LIB"/site-packages/gemcue-*.dist-info/RECORD
sed -i '' "s#$SRC#/Applications/gemcue.app/Contents/Resources/python#g" "$LIB"/_sysconfigdata_*.py
"$PY/bin/python3" -m compileall -q -f -j0 -s "$PY" -p /Applications/gemcue.app/Contents/Resources/python "$LIB" >/dev/null || true
rm -rf "$PY/bin" "$PY/include" "$PY/share" "$PY/lib/pkgconfig" "$PY"/lib/tcl* "$PY"/lib/tk* "$PY"/lib/itcl* "$PY"/lib/thread* "$PY"/lib/libtcl* \
       "$LIB"/{test,idlelib,tkinter,turtledemo,ensurepip,config-3.13-darwin} "$LIB"/lib-dynload/_tkinter* "$LIB"/site-packages/{pip,pip-*}
install_name_tool -id @rpath/libpython3.13.dylib "$PY/lib/libpython3.13.dylib"

clang -O2 -mmacosx-version-min=15.0 -I"$SRC/include/python3.13" launcher.c -L"$PY/lib" -lpython3.13 \
      -Wl,-rpath,@executable_path/../Resources/python/lib -o "$APP/Contents/MacOS/gemcue"
swiftc -O -target arm64-apple-macos15.0 menu/main.swift -o "$APP/Contents/MacOS/gemcue-menu"
UN="$APP/Contents/Resources/Uninstall gemcue.app"; mkdir -p "$UN/Contents/MacOS" "$UN/Contents/Resources"
{ echo 'let removeScript = #"""'; grep -v '^#' uninstaller/remove.sh; echo '"""#'; } > "$OUT/script.swift"
swiftc -O -D WITH_SCRIPT -target arm64-apple-macos15.0 uninstaller/main.swift "$OUT/script.swift" -o "$UN/Contents/MacOS/uninstall"; rm "$OUT/script.swift"
for l in "zh-Hant:移除 gemcue" "en:Uninstall gemcue" "ja:gemcue をアンインストール"; do
  mkdir "$UN/Contents/Resources/${l%%:*}.lproj"
  printf '"CFBundleDisplayName" = "%s";\n"CFBundleName" = "%s";\n' "${l#*:}" "${l#*:}" > "$UN/Contents/Resources/${l%%:*}.lproj/InfoPlist.strings"
done
cat > "$UN/Contents/Info.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>com.shiyulab.gemcue.uninstaller</string>
<key>CFBundleName</key><string>Uninstall gemcue</string>
<key>CFBundleDisplayName</key><string>Uninstall gemcue</string>
<key>LSHasLocalizedDisplayName</key><true/>
<key>CFBundleDevelopmentRegion</key><string>en</string>
<key>CFBundleExecutable</key><string>uninstall</string>
<key>CFBundleIconFile</key><string>gemcue</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>$VER</string>
<key>CFBundleVersion</key><string>$VER</string>
<key>LSMinimumSystemVersion</key><string>15.0</string>
</dict></plist>
PL
cp menu/icons/*.png "$APP/Contents/Resources/"
cp THIRD-PARTY-LICENSES.txt "$ROOT/LICENSE" "$ROOT/NOTICE" "$APP/Contents/Resources/"
for n in "Python 3.13" PyObjC OpenSSL SQLite Expat libffi XZ bzip2 mpdecimal libuuid; do
  grep -q "$n" "$APP/Contents/Resources/THIRD-PARTY-LICENSES.txt" || { echo "THIRD-PARTY-LICENSES.txt is missing $n"; exit 1; }
done

S=$OUT/gemcue.iconset; mkdir -p "$S"
cp icon/app-icon-64.png "$S/icon_32x32@2x.png"; cp icon/app-icon-128.png "$S/icon_128x128.png"
for f in 256:128x128@2x 256:256x256 512:256x256@2x 512:512x512 1024:512x512@2x; do
  sips -z ${f%%:*} ${f%%:*} icon/app-icon-1024.png --out "$S/icon_${f#*:}.png" >/dev/null
done
iconutil -c icns "$S" -o "$APP/Contents/Resources/gemcue.icns"; rm -rf "$S"
cp "$APP/Contents/Resources/gemcue.icns" "$UN/Contents/Resources/"
FILEICON=$OUT/file.icns; S=$OUT/file.iconset; mkdir -p "$S"
for f in 16:16x16 32:16x16@2x 32:32x32 64:32x32@2x 128:128x128 256:128x128@2x 256:256x256 512:256x256@2x 512:512x512 1024:512x512@2x; do
  sips -z ${f%%:*} ${f%%:*} icon/gemcue-icon-1024.png --out "$S/icon_${f#*:}.png" >/dev/null
done
iconutil -c icns "$S" -o "$FILEICON"; rm -rf "$S"
cat > "$APP/Contents/Info.plist" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>com.shiyulab.gemcue</string>
<key>CFBundleName</key><string>gemcue</string>
<key>CFBundleExecutable</key><string>gemcue</string>
<key>CFBundleIconFile</key><string>gemcue</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>$VER</string>
<key>CFBundleVersion</key><string>$VER</string>
<key>LSMinimumSystemVersion</key><string>15.0</string>
<key>LSUIElement</key><true/>
</dict></plist>
PL

WORDS=(-e "$HOME" -e "$ROOT" -e "/$(id -un)/")
for k in ComputerName LocalHostName HostName; do
  n=$(scutil --get $k 2>/dev/null || true); [ ${#n} -lt 4 ] || WORDS+=(-e "$n")
done
if LEAK=$(grep -rlF --binary-files=text "${WORDS[@]}" "$APP"); then
  echo "打包內容裡有這台電腦的路徑、帳號或名稱，停止：" >&2; echo "$LEAK" >&2; exit 1
fi

find "$PY" -type f \( -name '*.so' -o -name '*.dylib' \) -print0 | xargs -0 -P8 -n16 codesign -f -s "$ID" "${HARD[@]}" 2>"$OUT/sign.log" \
  || { cat "$OUT/sign.log" >&2; exit 1; }
rm -f "$OUT/sign.log"
codesign -f -s "$ID" "${HARD[@]}" -i com.shiyulab.gemcue.menu "$APP/Contents/MacOS/gemcue-menu"
codesign -f -s "$ID" "${HARD[@]}" "$UN"
codesign -f -s "$ID" "${HARD[@]}" "$APP"
codesign --verify --deep --strict "$APP"
echo "built $APP ($VER) $(du -sh "$APP" | cut -f1)"

staple() {
  xcrun notarytool submit "$1" --keychain-profile "$PROFILE" --wait
  xcrun stapler staple "$2"
}
if [ "$MODE" = notarize ]; then
  ditto -c -k --keepParent "$APP" "$OUT/gemcue.zip"
  staple "$OUT/gemcue.zip" "$APP"
  spctl -a -vv -t exec "$APP"
fi

R=$OUT/root; PKG=$OUT/gemcue-$VER.pkg
rm -rf "$R"; mkdir -p "$R/Applications" "$R/usr/local/bin"
ditto --noextattr --norsrc "$APP" "$R/Applications/gemcue.app"
ln -s /Applications/gemcue.app/Contents/MacOS/gemcue "$R/usr/local/bin/gemcue"
pkgbuild --quiet --analyze --root "$R" "$OUT/component.plist"
plutil -replace 0.BundleIsRelocatable -bool NO "$OUT/component.plist"
pkgbuild --quiet --root "$R" --component-plist "$OUT/component.plist" --scripts scripts --identifier com.shiyulab.gemcue --version "$VER" \
         --min-os-version 15.0 --ownership recommended --install-location / "$OUT/component.pkg"
cat > "$OUT/dist.xml" <<X
<?xml version="1.0" encoding="utf-8"?>
<installer-gui-script minSpecVersion="2">
  <title>gemcue $VER</title>
  <welcome file="welcome.html" mime-type="text/html"/>
  <conclusion file="conclusion.html" mime-type="text/html"/>
  <options customize="never" require-scripts="false" hostArchitectures="arm64"/>
  <volume-check><allowed-os-versions><os-version min="15.0"/></allowed-os-versions></volume-check>
  <choices-outline><line choice="gemcue"/></choices-outline>
  <choice id="gemcue" title="gemcue"><pkg-ref id="com.shiyulab.gemcue"/></choice>
  <pkg-ref id="com.shiyulab.gemcue" version="$VER">component.pkg</pkg-ref>
</installer-gui-script>
X
productbuild --quiet --distribution "$OUT/dist.xml" --resources installer --package-path "$OUT" "$OUT/raw.pkg"
mkdir "$OUT/raw"; (cd "$OUT/raw" && xar -xf ../raw.pkg && xar --distribution --compression none -cf ../clean.pkg *)
if [ -n "${PKG_ID:-}" ]; then productsign --sign "$PKG_ID" --timestamp "$OUT/clean.pkg" "$PKG" >/dev/null; else mv "$OUT/clean.pkg" "$PKG"; fi
if xar -f "$PKG" --dump-toc=- | grep -qE "<(user|group|uid|gid)>|$(id -un)"; then echo "the installer still names the account that built it"; exit 1; fi
rm -rf "$R" "$OUT/component.plist" "$OUT/component.pkg" "$OUT/dist.xml" "$OUT/raw" "$OUT/raw.pkg" "$OUT/clean.pkg"
if [ "$MODE" = notarize ]; then
  staple "$PKG" "$PKG"
  spctl -a -vv -t install "$PKG"
fi
echo "built $PKG $(du -h "$PKG" | cut -f1)"

D=$OUT/dmg; DMG=$OUT/gemcue-$VER.dmg
mkdir "$D"; cp "$PKG" "$D/"; ditto "$UN" "$D/Uninstall gemcue.app"; cp "$FILEICON" "$D/.VolumeIcon.icns"
swift seticon.swift "$FILEICON" "$D/gemcue-$VER.pkg"
hdiutil create -quiet -volname "gemcue $VER" -srcfolder "$D" -fs HFS+ -format UDRW "$OUT/rw.dmg"
mkdir "$OUT/mnt"; hdiutil attach -quiet -nobrowse -noautoopen -mountpoint "$OUT/mnt" "$OUT/rw.dmg"
xcrun SetFile -a C "$OUT/mnt" && rm -rf "$OUT/mnt/.fseventsd"; hdiutil detach -quiet "$OUT/mnt" || hdiutil detach -quiet -force "$OUT/mnt"
hdiutil convert -quiet "$OUT/rw.dmg" -format UDZO -o "$DMG"
rm -rf "$D" "$OUT/rw.dmg" "$OUT/mnt" "$FILEICON"
if [ "$ID" != - ]; then codesign -f -s "$ID" --timestamp "$DMG"; fi
if [ "$MODE" = notarize ]; then
  staple "$DMG" "$DMG"
  spctl -a -vv -t open --context context:primary-signature "$DMG"
fi
echo "built $DMG $(du -h "$DMG" | cut -f1)"
