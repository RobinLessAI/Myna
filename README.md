# Mitschrift

Lokale Transkription und Zusammenfassung nach Vorlagen, vollständig offline.
Für Windows und macOS (Apple-Chip).

- **Transkription:** [faster-whisper](https://github.com/SYSTRAN/faster-whisper) (Whisper Large v3 Turbo / Small)
- **Zusammenfassung:** [llama.cpp](https://github.com/ggml-org/llama.cpp) mit Qwen3-Modellen (Apache 2.0)
- **Oberfläche:** Qt for Python (PySide6)
- **Aufnahme:** Mikrofon + Computer-Ton (Windows: WASAPI-Loopback, Mac: ScreenCaptureKit-Hilfsprogramm)
- **Freier Prompt** und **Fragen an das Transkript** (Chat, lokal)
- **Export:** Word, PDF, Markdown, Text

Die Anleitung für Nutzer steht in [docs/ANLEITUNG.md](docs/ANLEITUNG.md).

---

## Installer bauen und veröffentlichen

Die Installer werden **automatisch von GitHub Actions** gebaut. Einen eigenen Mac oder
Windows-PC zum Bauen brauchst du nicht.

1. Code auf GitHub hochladen (Branch `main`). Jeder Push baut die Installer.
   Du findest sie unter **Actions → letzter Lauf → Artifacts** und kannst sie zum Testen herunterladen.
2. Für eine offizielle Version ein Tag setzen:
   ```bash
   git tag v1.0.0
   git push origin v1.0.0
   ```
   Daraufhin legt GitHub unter **Releases** einen Entwurf mit beiden Installern an.
   Prüfe ihn und klicke auf **Publish**.
3. Die Download-Links aus dem Release kannst du in deinem Kurs verlinken. Du kannst die
   Dateien auch herunterladen und direkt auf deiner Kursplattform hochladen.
   Größe: ca. 200–300 MB pro Installer.

> Die Version für das Programm steht in `mitschrift/config.py` (`APP_VERSION`).
> Bei einem Tag wird automatisch die Tag-Version verwendet.

### Warnmeldungen beim Installieren (Code-Signatur)

Ohne kostenpflichtige Code-Signatur zeigen Windows („Der Computer wurde durch Windows
geschützt“) und macOS („kann nicht geöffnet werden“) beim ersten Start eine Warnung.
Die Teilnehmer-Anleitung erklärt, wie man sie übergeht. Willst du die Warnungen ganz
vermeiden, brauchst du:

- **macOS:** Apple Developer Program (99 $/Jahr) für Signatur und Notarisierung
- **Windows:** ein Code-Signing-Zertifikat (z. B. Azure Trusted Signing, ab ca. 10 $/Monat)

Beides lässt sich nachträglich in `.github/workflows/build.yml` ergänzen.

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
pyinstaller packaging/mitschrift.spec --noconfirm
dist/Mitschrift/Mitschrift --selbsttest && cat selbsttest.txt
```

### Projektaufbau

| Datei/Ordner | Inhalt |
|---|---|
| `mitschrift/config.py` | Name, Version, Pfade, Einstellungen |
| `mitschrift/hardware.py` | Hardware-Erkennung und Profilvorschlag |
| `mitschrift/models.py` | Modellkatalog und einmaliger Download (einziger Internetzugriff) |
| `mitschrift/transcriber.py` | Transkription (faster-whisper) |
| `mitschrift/summarizer.py` | Zusammenfassung nach Vorlage/freiem Prompt und Fragen an das Transkript, mit Aufteilung langer Transkripte |
| `mitschrift/recorder.py` | Aufnahme Mikrofon + Computer-Ton, Mischung, Komprimierung (M4A) |
| `packaging/macos/systemaudio/` | Swift-Hilfsprogramm für Computer-Ton auf dem Mac (wird im Workflow kompiliert) |
| `mitschrift/templates.py` | Vorlagen laden/speichern |
| `mitschrift/exporter.py` | Export als Word/PDF/Markdown/Text |
| `mitschrift/gui/` | Oberfläche |
| `vorlagen/` | Mitgelieferte Vorlagen (werden beim ersten Start nach *Dokumente/Mitschrift/Vorlagen* kopiert) |
| `models.json` | Welche Modelle in welchem Profil verwendet werden |
| `packaging/` | PyInstaller, Inno Setup (Windows), DMG (Mac), Icon |

### Anpassen

- **Programmname:** `APP_NAME` in `mitschrift/config.py`, außerdem in `packaging/mitschrift.spec`,
  `packaging/windows/installer.iss` und `packaging/macos/build_dmg.sh`.
- **Icon:** `packaging/icon.png` (1024×1024) durch ein eigenes ersetzen.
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
