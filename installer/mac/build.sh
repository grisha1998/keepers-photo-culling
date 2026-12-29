#!/bin/bash
# Makes Keepers.app and Keepers.dmg. Runs on a Mac with Apple's command line tools. usage: build.sh folder
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd); root=$here/../..; out=$1; version=$(tr -d '\r\n' < "$root/installer/version.txt")
rm -rf "$out"; mkdir -p "$out"
python3 "$root/installer/pack.py" mac "$out/pack" "$out/loads" | head -1
app=$out/dmg/Keepers.app/Contents
mkdir -p "$app/MacOS" "$app/Resources"
sed "s/VERSION/$version/" "$here/Info.plist" > "$app/Info.plist"
swiftc -O -swift-version 5 -target arm64-apple-macosx15.0 -framework AppKit -framework WebKit -o "$app/MacOS/Keepers" "$here/Keepers.swift"
mv "$out/pack/"* "$app/Resources/"
mkdir "$out/Keepers.iconset"
for s in 16 32 128 256 512; do
  sips -z $s $s "$here/icon.png" --out "$out/Keepers.iconset/icon_${s}x$s.png" > /dev/null
  sips -z $((s * 2)) $((s * 2)) "$here/icon.png" --out "$out/Keepers.iconset/icon_${s}x$s@2x.png" > /dev/null
done
iconutil -c icns -o "$app/Resources/Keepers.icns" "$out/Keepers.iconset"
find "$app/Resources/python" \( -name '*.so' -o -name '*.dylib' -o -perm +111 \) -type f -print0 | xargs -0 file | grep Mach-O | cut -d: -f1 | sort -u | while read -r f; do codesign --force --sign - --timestamp=none "$f" 2> /dev/null; done
codesign --force --sign - --timestamp=none "$out/dmg/Keepers.app"
codesign --verify --strict "$out/dmg/Keepers.app"
ln -s /Applications "$out/dmg/Applications"
cp "$here/Read me first.txt" "$out/dmg/"
hdiutil create -volname Keepers -srcfolder "$out/dmg" -format ULMO -ov -quiet "$out/Keepers.dmg"
ls -la "$out/Keepers.dmg"; du -sh "$out/dmg/Keepers.app"
