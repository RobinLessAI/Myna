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

1. **Datei wählen**: Ziehe eine Audio- oder Videodatei in das Feld oben, klicke darauf – oder nimm direkt auf (siehe unten).
   Unterstützt werden u. a. MP3, WAV, M4A, MP4, MOV, MKV, WEBM, OGG und FLAC.
2. **Sprache** der Aufnahme wählen (meist „Deutsch“).
3. **Vorlage** wählen, z. B. „Besprechungsprotokoll“.
4. Auf **„Transkribieren und zusammenfassen“** klicken.

Du siehst live, wie der Text entsteht. Danach schreibt das Programm die Zusammenfassung.

### Meetings direkt aufnehmen

Rechts oben findest du den Bereich **Aufnahme**:

1. Wähle dein **Mikrofon** aus.
2. Klicke auf **„● Aufnahme starten“**. Aufgenommen werden immer **dein Mikrofon und der
   Computer-Ton** – also auch die anderen Teilnehmenden in Zoom, Teams, Google Meet usw.
   An den beiden Pegelanzeigen siehst du, dass beides ankommt.
3. Klicke auf **„■ Aufnahme beenden“**. Die Aufnahme wird im Ordner
   **Dokumente/Mitschrift/Aufnahmen** gespeichert und – wenn das Häkchen gesetzt ist – sofort
   transkribiert und zusammengefasst.

> ⚠️ **Rechtlicher Hinweis:** Gespräche dürfen nur mit Einverständnis aller Beteiligten
> aufgezeichnet werden (in Deutschland § 201 StGB). Frage zu Beginn kurz nach.

> 🎧 **Am besten mit Kopfhörern.** Ohne Kopfhörer nimmt das Mikrofon den Ton aus den
> Lautsprechern ein zweites Mal auf – die Stimmen der anderen wären doppelt (verhallt) in
> der Aufnahme. Dagegen hilft die **Echo-Unterdrückung** (standardmäßig eingeschaltet):
> Sie erkennt automatisch, wenn Lautsprecher-Echo im Mikrofon landet, und rechnet es heraus –
> so wie Zoom oder Teams es tun. Mit Kopfhörern bleibt dein Mikrofon unverändert.
> Grenzen: In den ersten Sekunden einer Aufnahme kann noch etwas Echo enthalten sein, und
> wenn mehrere gleichzeitig sprechen, wird die Transkription an diesen Stellen ungenauer.

**Mac:** Beim ersten Start einer Aufnahme fragt macOS nach zwei Berechtigungen:
**Mikrofon** und **Bildschirm- & Systemaudioaufnahme** (wird für den Computer-Ton benötigt –
es wird *kein* Bild aufgenommen). Erlaube beides. Falls du es versehentlich abgelehnt hast:
**Systemeinstellungen → Datenschutz & Sicherheit → Mikrofon** bzw.
**→ Bildschirm- & Systemaudioaufnahme** → „Mitschrift“ einschalten und das Programm neu starten.
Der Computer-Ton kann auf dem Mac ab macOS 13 (Ventura) aufgenommen werden.

### Eigene Anweisung (freier Prompt)

Statt einer Vorlage kannst du in der Vorlagen-Auswahl ganz unten
**„✏️ Eigene Anweisung (freier Prompt) …“** wählen. Dann erscheint ein Textfeld, in das du
frei schreibst, was das Sprachmodell mit dem Transkript machen soll – zum Beispiel:

- „Schreibe aus dem Gespräch einen LinkedIn-Beitrag mit höchstens 150 Wörtern.“
- „Liste alle Einwände des Kunden auf und formuliere zu jedem eine Antwort.“
- „Erstelle eine E-Mail an alle Teilnehmenden mit den Ergebnissen.“

Gefällt dir das Ergebnis, kannst du die Anweisung mit **„Als Vorlage speichern …“** dauerhaft
als Vorlage ablegen.

### Fragen an das Transkript

Im Reiter **„Fragen“** kannst du dem Sprachmodell Fragen zum Transkript stellen, z. B.
„Was hat Anna zum Budget gesagt?“ oder „Welche Termine wurden genannt?“. Die Antwort nennt,
wenn möglich, die Stelle mit Zeitstempel. Folgefragen („Und bis wann?“) beziehen sich auf den
bisherigen Verlauf. Auch das läuft komplett offline.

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

**Bei der Aufnahme fehlt der Computer-Ton (Pegel „Computer-Ton“ bleibt leer).**
Windows: Der Ton wird von dem Gerät aufgenommen, das in Windows als **Standard-Ausgabegerät**
eingestellt ist. Prüfe, dass die Meeting-Software auf dasselbe Gerät ausgibt.
Mac: Prüfe die Berechtigung „Bildschirm- & Systemaudioaufnahme“ (siehe oben).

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
