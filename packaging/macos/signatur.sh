#!/usr/bin/env bash
# Bereitet auf dem Build-Server eine feste Signatur für die Mac-App vor (freiwillig).
#
# macOS merkt sich Freigaben (Mikrofon, Systemaudio) für die Signatur der App. Ohne Zertifikat hat
# jeder Build eine andere, und nach einem Update gilt die alte Freigabe nicht mehr. Mit immer
# demselben Zertifikat bleibt sie erhalten. Es genügt ein selbst erstelltes (siehe README).
#
# Erwartet die GitHub-Secrets MAC_SIGN_P12 (Zertifikat als Base64) und MAC_SIGN_PASSWORD.
# Fehlen sie, wird wie bisher ohne Zertifikat (ad hoc) signiert.
set -euo pipefail

if [ -z "${MAC_SIGN_P12:-}" ]; then
  echo "Kein Zertifikat hinterlegt: Die App wird ad hoc signiert."
  exit 0
fi

KEYCHAIN="$RUNNER_TEMP/myna.keychain-db"
KEYCHAIN_PW="$(openssl rand -hex 16)"
P12="$RUNNER_TEMP/myna-signatur.p12"
CERT="$RUNNER_TEMP/myna-signatur.pem"
trap 'rm -f "$P12" "$CERT"' EXIT

printf '%s' "$MAC_SIGN_P12" | base64 --decode > "$P12"
security create-keychain -p "$KEYCHAIN_PW" "$KEYCHAIN"
security set-keychain-settings -lut 21600 "$KEYCHAIN"
security unlock-keychain -p "$KEYCHAIN_PW" "$KEYCHAIN"
security import "$P12" -k "$KEYCHAIN" -P "${MAC_SIGN_PASSWORD:-}" -T /usr/bin/codesign
security set-key-partition-list -S apple-tool:,apple: -s -k "$KEYCHAIN_PW" "$KEYCHAIN" > /dev/null
# shellcheck disable=SC2046  # mehrere Schlüsselbunde, je ein Argument
security list-keychains -d user -s "$KEYCHAIN" $(security list-keychains -d user | tr -d '"')

IDENTITY="$(security find-identity -p codesigning "$KEYCHAIN" | awk '$1 == "1)" { print $2; exit }')"
if [ -z "$IDENTITY" ]; then
  echo "Das Zertifikat in MAC_SIGN_P12 eignet sich nicht zum Signieren von Programmen." >&2
  exit 1
fi

# Selbst erstelltes Zertifikat: codesign verlangt, dass der Build-Server ihm vertraut
security find-certificate -p "$KEYCHAIN" > "$CERT"
if [ "$(openssl x509 -in "$CERT" -noout -subject_hash)" = "$(openssl x509 -in "$CERT" -noout -issuer_hash)" ]; then
  sudo security add-trusted-cert -d -r trustRoot -p codeSign -k /Library/Keychains/System.keychain "$CERT"
fi

echo "MAC_SIGN_IDENTITY=$IDENTITY" >> "$GITHUB_ENV"
echo "Die App wird mit dem hinterlegten Zertifikat signiert."
