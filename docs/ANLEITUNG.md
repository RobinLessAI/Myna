# Mitschrift – Anleitung

**Mitschrift** wandelt Audio- und Videoaufnahmen in Text um und erstellt daraus
Zusammenfassungen nach Vorlagen, zum Beispiel Besprechungsprotokolle, Interview-Auswertungen
oder Lernzusammenfassungen.

**Alles läuft auf deinem eigenen Computer.** Nach der Einrichtung braucht das Programm
kein Internet mehr. Deine Aufnahmen und Texte verlassen nie deinen Rechner.

---

## 1. Systemvoraussetzungen

| | Mindestens | Empfohlen |
|---|---|---|
| Betriebssystem | Windows 10/11 (64 Bit) oder macOS 12 mit Apple-Chip (M1–M4) | aktuelle Version |
| Arbeitsspeicher | 8 GB | 16 GB oder mehr |
| Freier Speicherplatz | 5 GB | 10 GB |
| Internet | nur einmalig für den Download der KI-Modelle | – |

## 2. Installation

### Windows

1. Lade `Mitschrift-…-Windows-Setup.exe` herunter und starte die Datei per Doppelklick.
2. Möglicherweise erscheint die Meldung **„Der Computer wurde durch Windows geschützt“**.
   Klicke dann auf **„Weitere Informationen“** und danach auf **„Trotzdem ausführen“**.
   *(Diese Meldung erscheint bei Programmen, die nicht über einen kostenpflichtigen
   Signaturdienst registriert sind. Sie bedeutet nicht, dass das Programm gefährlich ist.)*
3. Folge dem Installationsassistenten. Administratorrechte sind nicht nötig.

### Mac

1. Lade `Mitschrift-…-Mac-arm64.dmg` herunter und öffne die Datei per Doppelklick.
2. Ziehe **Mitschrift** auf den Ordner **Programme**.
3. Starte Mitschrift aus dem Programme-Ordner. Beim **ersten** Start meldet macOS:
   *„Mitschrift“ kann nicht geöffnet werden.* Klicke auf **„Fertig“** bzw. **„OK“**.
4. Öffne **Systemeinstellungen → Datenschutz & Sicherheit**. Scrolle ganz nach unten
   und klicke bei „Mitschrift wurde blockiert …“ auf **„Dennoch öffnen“**. Bestätige mit
   deinem Passwort.
5. Ab jetzt startet Mitschrift ganz normal.

## 3. Einrichtung beim ersten Start (einmalig, mit Internet)

Beim ersten Start erkennt Mitschrift deinen Computer und schlägt ein **Leistungsprofil** vor:

- **Kompakt**: für ältere Rechner mit 8 GB Arbeitsspeicher (ca. 3 GB Download)
- **Standard**: für die meisten Rechner (ca. 4 GB Download)
- **Stark**: für leistungsfähige Rechner ab 24 GB, liefert die besten Zusammenfassungen (ca. 7 GB Download)

Übernimm einfach den Vorschlag und klicke auf **„Herunterladen und loslegen“**.
Wird der Download unterbrochen, geht er beim nächsten Versuch an derselben Stelle weiter.

Danach funktioniert das Programm **dauerhaft ohne Internet**. Das Profil kannst du jederzeit
unter **Einstellungen → Leistungsprofil ändern** wechseln.

## 4. So funktioniert's

1. **Datei wählen**: Ziehe eine Audio- oder Videodatei in das Feld oben, oder klicke darauf.
   Unterstützt werden u. a. MP3, WAV, M4A, MP4, MOV, MKV, WEBM, OGG und FLAC.
2. **Sprache** der Aufnahme wählen (meist „Deutsch“).
3. **Vorlage** wählen, z. B. „Besprechungsprotokoll“.
4. Auf **„Transkribieren und zusammenfassen“** klicken.

Du siehst live, wie der Text entsteht. Danach schreibt das Programm die Zusammenfassung.

**Tipps**
- Im Reiter **Transkript** kannst du Hörfehler korrigieren und dann mit
  **„Neu zusammenfassen“** eine neue Zusammenfassung erstellen.
- Mit „Neu zusammenfassen“ kannst du dasselbe Transkript auch mit einer **anderen Vorlage**
  auswerten, ohne erneut zu transkribieren.
- Über **Datei → Transkript laden** kannst du auch vorhandene Texte zusammenfassen lassen.
- Mit **„Speichern …“** exportierst du als **Word**, **PDF**, **Markdown** oder **Text**.

### Wie lange dauert das?

Das hängt stark vom Computer ab. Grobe Richtwerte für **eine Stunde Aufnahme**:

| Computer | Transkription | Zusammenfassung |
|---|---|---|
| Mac mit M-Chip | 5–15 Min. | 1–4 Min. |
| Aktueller Windows-Laptop | 15–40 Min. | 3–10 Min. |
| Älterer Rechner (Profil „Kompakt“) | 20–60 Min. | 5–15 Min. |

Du kannst währenddessen normal weiterarbeiten.

## 5. Eigene Vorlagen

Unter **Vorlagen → Vorlagen bearbeiten** kannst du Vorlagen anpassen, kopieren oder neu
anlegen. Eine Vorlage beschreibt in normaler Sprache, wie die Zusammenfassung aussehen soll:

```
Fasse das Gespräch mit dieser Gliederung zusammen:

## Ziel des Gesprächs
Ein bis zwei Sätze.

## Ergebnisse
Stichpunkte mit allen Ergebnissen.

## Nächste Schritte
Tabelle mit den Spalten: Aufgabe | Wer | Bis wann
```

**Tipps für gute Vorlagen**
- Verwende Überschriften (`## …`) für jeden Abschnitt.
- Schreibe unter jede Überschrift kurz, *was* dort stehen soll und *wie lang*.
- Für Tabellen die Spalten mit `|` getrennt angeben.
- Soll die Zusammenfassung auf Englisch sein? Schreibe einfach „Antworte auf Englisch.“ in die Vorlage.

Die Vorlagen liegen als Textdateien im Ordner **Dokumente/Mitschrift/Vorlagen**. Du kannst
sie also auch mit anderen teilen oder sichern.

## 6. Häufige Fragen

**Werden meine Daten irgendwohin geschickt?**
Nein. Nur beim einmaligen Download der KI-Modelle verbindet sich das Programm mit dem
Internet (mit huggingface.co, einer bekannten Plattform für KI-Modelle). Danach finden
Transkription und Zusammenfassung ausschließlich auf deinem Computer statt.

**Kann ich das Programm auf einem Rechner ganz ohne Internet nutzen?**
Ja. Richte es auf einem Rechner mit Internet ein und kopiere dann den Modell-Ordner
(**Einstellungen → Modell-Ordner öffnen**) auf den anderen Rechner an dieselbe Stelle.

**Die Transkription enthält Fehler.**
Eine gute Aufnahmequalität hilft am meisten: Das Mikrofon sollte nah an den Sprechenden sein,
die Umgebung möglichst ruhig. Das Profil „Standard“ oder „Stark“ transkribiert genauer als „Kompakt“.

**Die Zusammenfassung enthält etwas, das so nicht gesagt wurde.**
KI-Modelle können sich irren. Prüfe wichtige Inhalte immer anhand des Transkripts.

**Das Programm meldet „Nicht genug Arbeitsspeicher“.**
Schließe andere Programme oder wähle unter Einstellungen das Profil „Kompakt“.

**Wie deinstalliere ich das Programm?**
- Windows: Einstellungen → Apps → Mitschrift → Deinstallieren (die Modelle werden mit entfernt).
- Mac: Mitschrift aus dem Programme-Ordner in den Papierkorb ziehen. Die Modelle liegen unter
  `~/Library/Application Support/Mitschrift` und können ebenfalls gelöscht werden.
