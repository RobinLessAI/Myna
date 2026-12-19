#!/usr/bin/env bash
# Erstellt aus dist/Myna (PyInstaller) ein AppImage: eine einzelne Datei, die auf
# den meisten Linux-Systemen (Ubuntu 22.04 und neuer, Fedora, Mint …) direkt startet.
set -euo pipefail
APP_NAME="Myna"
VERSION="${1:-1.0.0}"
ARCH="$(uname -m)"
APPDIR="build/${APP_NAME}.AppDir"
rm -rf "$APPDIR"
mkdir -p "$APPDIR/usr/bin" "$APPDIR/usr/share/applications" "$APPDIR/usr/share/icons/hicolor/256x256/apps"
cp -a "dist/${APP_NAME}/." "$APPDIR/usr/bin/"

cat > "$APPDIR/AppRun" <<'RUN'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/bin/Myna" "$@"
RUN
chmod +x "$APPDIR/AppRun"

cat > "$APPDIR/myna.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=${APP_NAME}
Comment=Transkription und Zusammenfassung, komplett offline
Exec=Myna %f
Icon=myna
Categories=AudioVideo;Office;
MimeType=audio/mpeg;audio/wav;audio/x-wav;audio/mp4;audio/x-m4a;audio/ogg;audio/flac;video/mp4;video/quicktime;video/webm;
Terminal=false
X-AppImage-Version=${VERSION}
DESK
cp "$APPDIR/myna.desktop" "$APPDIR/usr/share/applications/"
python3 -c "from PIL import Image; Image.open('packaging/icon.png').resize((256, 256)).save('$APPDIR/myna.png')"
cp "$APPDIR/myna.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/myna.png"
ln -sf myna.png "$APPDIR/.DirIcon"

TOOL="build/appimagetool-${ARCH}.AppImage"
if [ ! -x "$TOOL" ]; then
  curl -fsSL -o "$TOOL" "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-${ARCH}.AppImage"
  chmod +x "$TOOL"
fi
mkdir -p dist
OUT="dist/${APP_NAME}-${VERSION}-Linux-${ARCH}.AppImage"
ARCH="$ARCH" "$TOOL" --appimage-extract-and-run "$APPDIR" "$OUT"
echo "Erstellt: $OUT"
