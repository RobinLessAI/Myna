# Myna – Anleitung

**Myna** wandelt Audio- und Videoaufnahmen in Text um, erkennt, wer wann spricht, und erstellt
daraus Zusammenfassungen nach Vorlagen, zum Beispiel Besprechungsprotokolle, Interview-Auswertungen
oder Lernzusammenfassungen.

**Alles läuft auf deinem eigenen Computer.** Nach der Einrichtung braucht Myna kein Internet
mehr. Deine Aufnahmen und Texte verlassen nie deinen Rechner.

---

## 1. Systemvoraussetzungen

| | Mindestens | Empfohlen |
|---|---|---|
| Betriebssystem | Windows 10/11 (64 Bit), macOS 12 (Apple-Chip oder Intel) oder Linux (z. B. Ubuntu 22.04) | aktuelle Version |
| Arbeitsspeicher | 8 GB | 16 GB oder mehr |
| Freier Speicherplatz | 5 GB | 10 GB |
| Internet | nur einmalig für den Download der KI-Modelle | – |

## 2. Installation

### Windows

1. Lade `Myna-…-Windows-Setup.exe` herunter und starte die Datei per Doppelklick.
2. Möglicherweise erscheint die Meldung **„Der Computer wurde durch Windows geschützt“**.
   Klicke dann auf **„Weitere Informationen“** und danach auf **„Trotzdem ausführen“**.
   *(Diese Meldung erscheint bei Programmen, die nicht über einen kostenpflichtigen
   Signaturdienst registriert sind. Sie bedeutet nicht, dass das Programm gefährlich ist.)*
3. Folge dem Installationsassistenten. Administratorrechte sind nicht nötig.

### Mac

Es gibt zwei Versionen. Welche du brauchst, siehst du unter  → **Über diesen Mac**:
Steht dort **„Chip: Apple M1“** (M2, M3, M4 …), nimm `Myna-…-Mac-Apple-Chip.dmg`.
Steht dort **„Prozessor: Intel“**, nimm `Myna-…-Mac-Intel.dmg`.

1. Öffne die DMG-Datei per Doppelklick.
2. Ziehe **Myna** auf den Ordner **Programme**.
3. Starte Myna aus dem Programme-Ordner. Beim **ersten** Start meldet macOS:
   *„Myna“ kann nicht geöffnet werden.* Klicke auf **„Fertig“** bzw. **„OK“**.
4. Öffne **Systemeinstellungen → Datenschutz & Sicherheit**. Scrolle ganz nach unten
   und klicke bei „Myna wurde blockiert …“ auf **„Dennoch öffnen“**. Bestätige mit
   deinem Passwort.
5. Ab jetzt startet Myna ganz normal.

### Linux

1. Lade `Myna-…-Linux-x86_64.AppImage` herunter.
2. Mache die Datei ausführbar: Rechtsklick → **Eigenschaften → Als Programm ausführen erlauben**
   oder im Terminal `chmod +x Myna-*.AppImage`.
3. Starte sie per Doppelklick. Eine Installation ist nicht nötig.

## 3. Einrichtung beim ersten Start (einmalig, mit Internet)

Beim ersten Start erkennt Myna deinen Computer und schlägt ein **Leistungsprofil** vor:

- **Kompakt**: für ältere Rechner mit 8 GB Arbeitsspeicher (ca. 3 GB Download)
- **Standard**: für die meisten Rechner (ca. 4 GB Download)
- **Stark**: für leistungsfähige Rechner ab 24 GB, liefert die besten Zusammenfassungen (ca. 7 GB Download)

Übernimm einfach den Vorschlag und klicke auf **„Herunterladen und loslegen“**.
Wird der Download unterbrochen, geht er beim nächsten Versuch an derselben Stelle weiter.

Danach funktioniert Myna **dauerhaft ohne Internet**. Das Profil kannst du jederzeit unter
**Einstellungen → Leistungsprofil** wechseln. Dort siehst du auch, welche Modelle genau
verwendet werden.

## 4. Die Oberfläche

Links ist die **Seitenleiste** (mit dem Symbol oben rechts ein- und ausklappbar):

| Menüpunkt | Wofür |
|---|---|
| **Neue Aufnahme** | Datei wählen und transkribieren |
| **Archiv** | alle bisherigen Aufnahmen mit Transkript und Zusammenfassung, durchsuchbar |
| **Aufnehmen** | Meeting direkt aufnehmen (Mikrofon + Computer-Ton) |
| **Chatbot** | Fragen an das geöffnete Transkript stellen |
| **Vorlagen** | Vorlagen ansehen, bearbeiten und neu anlegen |
| **Einstellungen** | Leistungsprofil, Sprechererkennung, Aufnahme, Speicherorte |
| **Information** | Version und Hersteller |

Darunter stehen unter **Zuletzt** deine letzten drei Aufnahmen.

## 5. So funktioniert's

1. Klicke auf **Neue Aufnahme**. Ziehe eine Audio- oder Videodatei in das Feld oder klicke darauf.
   Unterstützt werden u. a. MP3, WAV, M4A, MP4, MOV, MKV, WEBM, OGG und FLAC.
2. **Sprache** der Aufnahme wählen (meist „Deutsch“).
3. **Vorlage** wählen, z. B. „Besprechungsprotokoll“.
4. **Sprecher erkennen**: „Automatisch“ lassen oder die Anzahl der Personen angeben
   (das ist genauer, wenn du sie kennst).
5. Auf **„Transkribieren und zusammenfassen“** klicken.

Du siehst live, wie der Text entsteht. Oben in der Mitte wechselst du zwischen
**Transkript**, **Zusammenfassung** und **Download**.

### Sprecher benennen

Nach der Transkription erkennt Myna, wer wann spricht, und zeigt für jede Person eine Karte:

1. Klicke auf ▶, um einen **echten Ausschnitt** dieser Person zu hören.
   Mit **„Andere Stimmprobe“** hörst du eine weitere Stelle.
2. Trage den **Namen** ein. Im Transkript steht sofort der Name statt „Sprecher 1“.
3. Hat Myna eine Person versehentlich doppelt erkannt, klicke auf einer der beiden Karten auf
   **„Zusammenführen mit …“** und wähle die andere aus. Aus zwei Karten wird eine, und das
   Transkript stimmt sofort. Das geht beliebig oft nacheinander. Mit **„Rückgängig“** (oben rechts)
   nimmst du es zurück, solange der Eintrag geöffnet ist.
4. Wurde die Zusammenfassung schon vorher erstellt, erscheint ein Hinweis
   **„Neu zusammenfassen“**, damit die Sprecher auch dort stimmen.

Die Karten findest du auch später: Eintrag im **Archiv** öffnen → **„Sprecher bearbeiten“**.

### Meetings direkt aufnehmen

1. Öffne **Aufnehmen** und wähle dein **Mikrofon** aus.
2. Klicke auf den roten Knopf. Aufgenommen werden immer **dein Mikrofon und der
   Computer-Ton**, also auch die anderen Teilnehmenden in Zoom, Teams, Google Meet usw.
   An den beiden Pegelanzeigen siehst du, dass beides ankommt. Während der Aufnahme
   steht die Zeit auch in der Seitenleiste.
3. Klicke auf den Stopp-Knopf. Die Aufnahme wird im Ordner **Dokumente/Myna/Aufnahmen**
   gespeichert und, wenn das Häkchen gesetzt ist, sofort transkribiert und zusammengefasst.

> ⚠️ **Rechtlicher Hinweis:** Gespräche dürfen nur mit Einverständnis aller Beteiligten
> aufgezeichnet werden (in Deutschland § 201 StGB). Frage zu Beginn kurz nach.

> 🎧 **Am besten mit Kopfhörern.** Ohne Kopfhörer nimmt das Mikrofon den Ton aus den
> Lautsprechern ein zweites Mal auf. Die Stimmen der anderen wären dann doppelt (verhallt) in
> der Aufnahme. Dagegen hilft die **Echo-Unterdrückung** (standardmäßig eingeschaltet):
> Sie erkennt automatisch, wenn Lautsprecher-Echo im Mikrofon landet, und rechnet es heraus,
> so wie Zoom oder Teams es tun. Mit Kopfhörern bleibt dein Mikrofon unverändert.

**Mac:** macOS fragt nach zwei Berechtigungen: **Mikrofon** (gleich nach dem ersten Start von
Myna) und **Systemaudio** (bei der ersten Aufnahme, wird für den Computer-Ton benötigt). Ab macOS 14.2
reicht dafür „Nur Aufnahme von Systemaudio“, es wird *kein* Bild aufgenommen. Erlaube beides.
Falls du es versehentlich abgelehnt hast: **Systemeinstellungen → Datenschutz & Sicherheit →
Mikrofon** bzw. **→ Bildschirm- & Systemaudioaufnahme** (Abschnitt „Nur Aufnahme von
Systemaudio“) → „Myna“ einschalten und Myna neu starten. Auf macOS 13 bis 14.1 muss Myna in der
oberen Liste „Bildschirm- & Systemaudioaufnahme“ stehen.

Klappt es nach einem Update von Myna trotz eingeschaltetem Schalter nicht mehr, siehe
„Häufige Fragen“ → *Das Mikrofon liefert keinen Ton*.
Der Computer-Ton kann auf dem Mac ab macOS 13 (Ventura) aufgenommen werden.

**Linux:** Der Computer-Ton wird über PulseAudio bzw. PipeWire aufgenommen (bei aktuellen
Systemen vorhanden).

**Die Aufnahme läuft ab dem Klick**, auch wenn noch niemand spricht und am Computer nichts abgespielt
wird. Sprich oder starte dein Video, wann du willst.

**Fällt das Mikrofon während der Aufnahme aus** (z. B. Headset abgezogen oder Akku leer), zeigt
Myna einen Hinweis und verbindet es selbst neu, notfalls mit dem Standard-Mikrofon. Die Aufnahme läuft
so lange weiter: Der Computer-Ton bleibt erhalten, statt des Mikrofons ist Stille zu hören.

### Eigene Anweisung (freier Prompt)

Statt einer Vorlage kannst du ganz unten in der Vorlagen-Auswahl
**„Eigene Anweisung (freier Prompt)“** wählen. Dann erscheint ein Textfeld, in das du
frei schreibst, was das Sprachmodell mit dem Transkript machen soll, zum Beispiel:

- „Schreibe aus dem Gespräch einen LinkedIn-Beitrag mit höchstens 150 Wörtern.“
- „Liste alle Einwände des Kunden auf und formuliere zu jedem eine Antwort.“
- „Erstelle eine E-Mail an alle Teilnehmenden mit den Ergebnissen.“

Brauchst du die Anweisung öfter, lege sie unter **Vorlagen → Neue Vorlage** dauerhaft an.

### Chatbot: Fragen an das Transkript

Unter **Chatbot** stellst du dem Sprachmodell Fragen zum geöffneten Transkript, z. B.
„Was hat Anna zum Budget gesagt?“ oder „Welche Termine wurden genannt?“. Die Antwort nennt,
wenn möglich, die Stelle mit Zeitstempel. Folgefragen („Und bis wann?“) beziehen sich auf den
bisherigen Verlauf. Auch das läuft komplett offline.

### Archiv

Jede Transkription landet automatisch im **Archiv**, mit Transkript, Sprechernamen,
Stimmproben und Zusammenfassung. Du kannst nach Namen und nach Wörtern im Transkript
suchen, sortieren, Einträge umbenennen (Stift) und löschen (Papierkorb).
Beim Löschen wird eine Aufnahme aus Myna mit gelöscht. Selbst gewählte Dateien bleiben
immer, wo sie sind.

**Aufnahme anhören:** Klicke links neben dem Namen auf ▶. Unten erscheint eine Abspielleiste, mit
der du anhältst und an jede Stelle springst (klicken, ziehen oder mit den Pfeiltasten 5 Sekunden
vor und zurück). Die Aufnahme läuft weiter, während du in Myna etwas anderes ansiehst. Im
geöffneten Eintrag gibt es dafür den Knopf **„Anhören“** über dem Transkript; die Zeiten in der
Leiste passen zu den Zeitstempeln. Startest du eine neue Aufnahme, endet die Wiedergabe, damit sie
nicht mit aufgenommen wird.

### Speichern

Unter **Download** speicherst du Transkript und Zusammenfassung als **Word**, **PDF**,
**Markdown** oder **Text**. Die Zusammenfassung kannst du vorher direkt im Programm
bearbeiten. Mit **„Neu zusammenfassen“** wertest du dasselbe Transkript mit einer anderen
Vorlage aus, ohne erneut zu transkribieren.

### Wie lange dauert das?

Das hängt stark vom Computer ab. Grobe Richtwerte für **eine Stunde Aufnahme**:

| Computer | Transkription | Zusammenfassung |
|---|---|---|
| Mac mit Apple-Chip | 5–15 Min. | 1–4 Min. |
| Aktueller Windows-Laptop | 15–40 Min. | 3–10 Min. |
| Älterer Rechner / Mac mit Intel (Profil „Kompakt“) | 20–60 Min. | 5–15 Min. |

Die Sprechererkennung braucht zusätzlich nur etwa eine Minute. Du kannst währenddessen
normal weiterarbeiten.

## 6. Eigene Vorlagen

Unter **Vorlagen** kannst du Vorlagen anklicken und anpassen oder mit **„Neue Vorlage“** neu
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

Die Vorlagen liegen als Textdateien im Ordner **Dokumente/Myna/Vorlagen**. Du kannst
sie also auch mit anderen teilen oder sichern.

## 7. Häufige Fragen

**Das Mikrofon liefert keinen Ton (Mac), z. B. nach einem Update von Myna.**
macOS merkt sich die Freigabe für genau eine Programmversion. Nach einem Update gilt der
eingeschaltete Schalter manchmal nicht mehr, ohne dass macOS erneut fragt. Auf der Seite
**Aufnehmen** erscheint dann ein gelber Hinweis. So setzt du die Freigabe zurück:
1. Im Hinweis auf **Freigabe zurücksetzen** klicken.
2. Im Fenster von macOS **Erlauben** wählen. Erscheint kein Fenster, Myna beenden und neu starten.

Erscheint kein Hinweis oder klappt es so nicht, geht es auch von Hand:
1. Myna beenden.
2. Das Programm **Terminal** öffnen (Programme → Dienstprogramme) und eingeben:
   `tccutil reset Microphone de.robinweniger.myna` – dann die Eingabetaste drücken.
   Fehlt auch der Computer-Ton, zusätzlich: `tccutil reset AudioCapture de.robinweniger.myna`
   und `tccutil reset ScreenCapture de.robinweniger.myna`.
3. Myna starten und den Zugriff erlauben.

Hilft das nicht, den Mac neu starten.

**Bei der Aufnahme fehlt der Computer-Ton (Pegel „Computer-Ton“ bleibt leer).**
Windows: Der Ton wird von dem Gerät aufgenommen, das in Windows als **Standard-Ausgabegerät**
eingestellt ist. Prüfe, dass die Meeting-Software auf dasselbe Gerät ausgibt.
Mac: Prüfe die Berechtigung für Systemaudio (siehe oben).

**Die Sprecher wurden nicht richtig erkannt.**
Gib beim nächsten Mal unter „Sprecher erkennen“ die genaue Anzahl der Personen an.
Doppelt erkannte Personen führst du auf den Sprecherkarten mit **„Zusammenführen mit …“** zusammen.
Sprechen mehrere gleichzeitig oder ist die Aufnahme sehr leise, wird die Erkennung ungenauer.

**Werden meine Daten irgendwohin geschickt?**
Nein. Nur beim einmaligen Download der KI-Modelle verbindet sich Myna mit dem
Internet (mit huggingface.co, einer bekannten Plattform für KI-Modelle). Danach finden
Transkription, Sprechererkennung und Zusammenfassung ausschließlich auf deinem Computer statt.

**Kann ich Myna auf einem Rechner ganz ohne Internet nutzen?**
Ja. Richte es auf einem Rechner mit Internet ein und kopiere dann den Modell-Ordner
(**Einstellungen → Speicherorte → KI-Modelle → Öffnen**) auf den anderen Rechner an dieselbe Stelle.

**Die Transkription enthält Fehler.**
Eine gute Aufnahmequalität hilft am meisten: Das Mikrofon sollte nah an den Sprechenden sein,
die Umgebung möglichst ruhig. Das Profil „Standard“ oder „Stark“ transkribiert genauer als „Kompakt“.

**Die Zusammenfassung enthält etwas, das so nicht gesagt wurde.**
KI-Modelle können sich irren. Prüfe wichtige Inhalte immer anhand des Transkripts.

**Myna meldet „Nicht genug Arbeitsspeicher“.**
Schließe andere Programme oder wähle unter Einstellungen das Profil „Kompakt“.

**Wie deinstalliere ich Myna?**
- Windows: Einstellungen → Apps → Myna → Deinstallieren (die Modelle werden mit entfernt).
- Mac: Myna aus dem Programme-Ordner in den Papierkorb ziehen. Modelle und Archiv liegen unter
  `~/Library/Application Support/Myna` und können ebenfalls gelöscht werden.
- Linux: die AppImage-Datei löschen. Modelle und Archiv liegen unter `~/.local/share/Myna`.
