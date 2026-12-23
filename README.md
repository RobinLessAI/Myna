# Myna

Lokale Transkription mit Sprechererkennung und Zusammenfassung nach Vorlagen, komplett offline.
Für Windows, macOS (Apple-Chip und Intel) und Linux.

- **Transkription:** [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (Whisper large-v3-turbo / small)
- **Sprechererkennung:** WeSpeaker ResNet34 über ONNX Runtime, Stimmproben zum Benennen, doppelt erkannte Personen zusammenführen
- **Zusammenfassung:** [llama.cpp](https://github.com/ggml-org/llama.cpp) mit Qwen3-Modellen (Apache 2.0)
- **Oberfläche:** Qt for Python (PySide6)
- **Aufnahme:** Mikrofon + Computer-Ton (Windows: WASAPI-Loopback, Mac: ScreenCaptureKit-Hilfsprogramm,
  Linux: PulseAudio/PipeWire-Monitor), mit Echo-Unterdrückung (WebRTC AEC3)
- **Archiv** mit Anhören der ganzen Aufnahme, **freier Prompt** und **Chatbot** (Fragen an das Transkript, lokal)
- **Export:** Word, PDF, Markdown, Text

Die Anleitung für Nutzer steht in [docs/ANLEITUNG.md](docs/ANLEITUNG.md).

![Sprecher benennen](docs/screenshots/sprecher.png)

| Start | Zusammenfassung | Archiv |
|---|---|---|
| ![](docs/screenshots/start.png) | ![](docs/screenshots/zusammenfassung.png) | ![](docs/screenshots/archiv.png) |

---

## Installer bauen und veröffentlichen

Die Installer werden **automatisch von GitHub Actions** gebaut. Einen eigenen Mac oder
Windows-PC zum Bauen brauchst du nicht.

| System | Datei | Build-Server |
|---|---|---|
| Windows 10/11 | `Myna-…-Windows-Setup.exe` (Inno Setup) | `windows-latest` |
| Mac mit Apple-Chip | `Myna-…-Mac-Apple-Chip.dmg` | `macos-15` |
| Mac mit Intel-Chip | `Myna-…-Mac-Intel.dmg` | `macos-15-intel` |
| Linux | `Myna-…-Linux-x86_64.AppImage` | `ubuntu-22.04` |

1. Code auf GitHub hochladen (Branch `main`). Jeder Push baut alle Installer.
   Du findest sie unter **Actions → letzter Lauf → Artifacts** und kannst sie zum Testen herunterladen.
2. Für eine offizielle Version ein Tag setzen:
   ```bash
   git tag v1.0.0
   git push origin v1.0.0
   ```
   Daraufhin legt GitHub unter **Releases** einen Entwurf mit allen Installern an.
   Prüfe ihn und klicke auf **Publish**.
3. Die Download-Links aus dem Release kannst du in deinem Kurs verlinken. Bei einem privaten
   Repository sind diese Links nur für dich sichtbar: Lade die Dateien dann herunter und auf
   deiner Kursplattform hoch. Größe: ca. 250–400 MB pro Installer.

> Die Version steht in `myna/config.py` (`APP_VERSION`).
> Bei einem Tag wird automatisch die Tag-Version verwendet.

**Hinweis Mac mit Intel-Chip:** Für Intel-Macs gibt es onnxruntime nur bis Version 1.23
(`requirements.txt` legt das automatisch fest). llama.cpp läuft dort ohne Metal auf dem Prozessor,
das Profil „Kompakt“ ist meist die beste Wahl.

### Warnmeldungen beim Installieren (Code-Signatur)

Ohne kostenpflichtige Code-Signatur zeigen Windows („Der Computer wurde durch Windows
geschützt“) und macOS („kann nicht geöffnet werden“) beim ersten Start eine Warnung.
Die Teilnehmer-Anleitung erklärt, wie man sie übergeht. Willst du die Warnungen ganz
vermeiden, brauchst du:

- **macOS:** Apple Developer Program (99 $/Jahr) für Signatur und Notarisierung
- **Windows:** ein Code-Signing-Zertifikat (z. B. Azure Trusted Signing, ab ca. 10 $/Monat)

Beides lässt sich nachträglich in `.github/workflows/build.yml` ergänzen.

### Mac: Mikrofon-Freigabe über Updates hinweg behalten

macOS merkt sich die Mikrofon-Freigabe für die Signatur der App. Ohne Zertifikat hat jeder Build eine
andere, und nach jedem Update müssen alle Mac-Nutzer die Freigabe neu erteilen. Mit immer demselben
Zertifikat sollte sie erhalten bleiben. Dafür genügt ein selbst erstelltes, kostenloses Zertifikat (die
Warnung beim ersten Start bleibt damit bestehen). Einmalig im Terminal auf einem Mac:

```bash
openssl req -x509 -newkey rsa:2048 -nodes -days 7300 -subj "/CN=Myna Signatur" \
  -addext "keyUsage=critical,digitalSignature" -addext "extendedKeyUsage=critical,codeSigning" \
  -keyout myna-signatur.key -out myna-signatur.pem
openssl pkcs12 -export -inkey myna-signatur.key -in myna-signatur.pem -out myna-signatur.p12
base64 -i myna-signatur.p12 | pbcopy
```

Der zweite Befehl fragt nach einem neuen Passwort. Danach auf GitHub unter **Settings → Secrets and
variables → Actions** zwei Secrets anlegen:

- `MAC_SIGN_P12`: den Inhalt der Zwischenablage einfügen
- `MAC_SIGN_PASSWORD`: das gewählte Passwort

Die Datei `myna-signatur.p12` und das Passwort sicher aufbewahren (nicht ins Repository legen): Mit einem
neuen Zertifikat müssten alle die Freigabe noch einmal erteilen. Ohne diese Secrets wird wie bisher ohne
Zertifikat signiert.

---

## Entwicklung

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python run.py                    # Programm starten
QT_QPA_PLATFORM=offscreen python -m pytest -q tests
```

Selbsttest des gebauten Programms (prüft alle eingebauten Bibliotheken, ohne Modelle):

```bash
pyinstaller packaging/myna.spec --noconfirm
dist/Myna/Myna --selbsttest && cat selbsttest.txt
```

### Projektaufbau

| Datei/Ordner | Inhalt |
|---|---|
| `myna/config.py` | Name, Version, Hersteller, Pfade, Einstellungen |
| `myna/hardware.py` | Hardware-Erkennung und Profilvorschlag |
| `myna/models.py` | Modellkatalog und einmaliger Download (einziger Internetzugriff) |
| `myna/transcriber.py` | Transkription (faster-whisper), Transkript mit Sprechern |
| `myna/diarization.py` | Sprechererkennung (Stimm-Merkmale je Abschnitt + Clustering) und Stimmproben |
| `myna/summarizer.py` | Zusammenfassung nach Vorlage/freiem Prompt und Chatbot, mit Aufteilung langer Transkripte |
| `myna/archive.py` | Archiv: Einträge speichern, suchen, umbenennen, löschen |
| `myna/recorder.py` | Aufnahme Mikrofon + Computer-Ton, Echo-Unterdrückung, Komprimierung (M4A) |
| `myna/player.py` | Abspielen von Aufnahmen und Stimmproben (soundcard + PyAV) |
| `myna/templates.py` | Vorlagen laden/speichern |
| `myna/exporter.py` | Export als Word/PDF/Markdown/Text |
| `myna/gui/` | Oberfläche (Seitenleiste, Arbeitsbereich, Archiv, Aufnehmen, Chatbot, Vorlagen, Einstellungen) |
| `myna/assets/` | Logo, Herstellerlogo, Symbole |
| `vorlagen/` | Mitgelieferte Vorlagen (werden beim ersten Start nach *Dokumente/Myna/Vorlagen* kopiert) |
| `models.json` | Welche Modelle in welchem Profil verwendet werden |
| `packaging/` | PyInstaller, Inno Setup (Windows), DMG (Mac), AppImage (Linux), Icon, Swift-Hilfsprogramm |

### Anpassen

- **Programmname/Hersteller:** `myna/config.py`, außerdem `packaging/myna.spec`,
  `packaging/windows/installer.iss`, `packaging/macos/build_dmg.sh` und `packaging/linux/build_appimage.sh`.
- **Logo:** `myna/assets/logo.svg` ändern und `python packaging/make_icon.py` ausführen.
- **Vorlagen:** Dateien in `vorlagen/` bearbeiten oder ergänzen.
- **Modelle:** `models.json` bearbeiten. Jedes GGUF-Modell von huggingface.co funktioniert,
  sofern llama.cpp es unterstützt. Für Tests kann eine angepasste `models.json` auch in den
  Datenordner des Programms gelegt werden, die hat dann Vorrang.

### Wie lange Aufnahmen verarbeitet werden

Passt das Transkript nicht auf einmal in das Sprachmodell (Kontext 6–16k Token, je nach Profil),
wird es in Abschnitte geteilt. Für jeden Abschnitt entstehen zuerst ausführliche Notizen,
aus denen dann die Zusammenfassung nach Vorlage geschrieben wird.

---

## Lizenzen

Siehe [THIRD_PARTY_LICENSES.md](THIRD_PARTY_LICENSES.md). Alle verwendeten Komponenten
erlauben die kostenlose Weitergabe, auch im Rahmen eines kostenpflichtigen Kurses.
Das Modell für die Sprechererkennung steht unter CC BY 4.0 (Namensnennung, steht im
Fenster „Information → Lizenzen anzeigen“).
