#!/usr/bin/env bash
# Erstellt aus dist/Myna.app ein DMG-Abbild zum Herunterladen.
set -euo pipefail
APP_NAME="Myna"
VERSION="${1:-1.0.0}"
case "$(uname -m)" in arm64) ARCH="Apple-Chip" ;; *) ARCH="Intel" ;; esac
STAGE="$(mktemp -d)"
cp -R "dist/${APP_NAME}.app" "$STAGE/"
ln -s /Applications "$STAGE/Programme"
mkdir -p dist
OUT="dist/${APP_NAME}-${VERSION}-Mac-${ARCH}.dmg"
rm -f "$OUT"
hdiutil create -volname "$APP_NAME" -srcfolder "$STAGE" -ov -format UDZO "$OUT"
rm -rf "$STAGE"
echo "Erstellt: $OUT"
