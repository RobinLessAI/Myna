"""Sprechernamen automatisch aus dem Gespräch erkennen.

Stellt sich jemand vor („Ich bin Anna …“) oder wird direkt angesprochen und antwortet
(„Ben, wie sieht es bei dir aus?“), ordnet das lokale Sprachmodell den Namen dem
erkannten Sprecher zu. Unsichere Fälle bleiben leer; die Namen lassen sich jederzeit
von Hand ändern.

Schutz vor Fehlern: Ein Name wird nur übernommen, wenn er wörtlich im Transkript vorkommt
und das Gespräch ihn belegt (der Sprecher nennt ihn selbst, oder er wird damit angesprochen
und antwortet direkt danach). Kein Name darf zwei Sprechern gleichzeitig gehören.
"""
from __future__ import annotations

import json
import re
import threading

from .transcriber import Transcript, fmt_time

# Wörter, die keine Namen sind, aber gern als „Name“ zurückkommen
_NOT_NAMES = {
    "sprecher", "sprecherin", "speaker", "moderator", "moderatorin", "unbekannt", "unknown",
    "null", "none", "keiner", "niemand", "person", "teilnehmer", "teilnehmerin", "ich", "du",
    "er", "sie", "wir", "ihr", "herr", "frau", "kunde", "kundin", "team", "alle",
}

SYSTEM = (
    "Du ordnest in einem Gesprächstranskript den automatisch erkannten Sprechern ihre echten "
    "Namen zu. Antworte ausschließlich mit einem JSON-Objekt."
)

PROMPT = """Im folgenden Transkript sind die Sprecher automatisch nummeriert („Sprecher 1“, „Sprecher 2“ …).
Finde für jeden Sprecher seinen echten Namen, aber NUR wenn er eindeutig aus dem Gespräch hervorgeht:
- Die Person stellt sich selbst vor („Ich bin Anna“, „Mein Name ist Ben Müller“, „Hier ist Clara“).
- Die Person wird direkt mit Namen angesprochen oder aufgerufen und der nächste Beitrag ist ihre
  Antwort – auch wenn die Antwort kurz ist („Lisa, übernimmst du das?“ – „Mache ich.“ → dieser
  Sprecher ist Lisa).
Wird jemand nur über Dritte erwähnt, ohne angesprochen zu werden („Das hat Peter gestern gesagt“),
ist das KEIN Hinweis auf einen Sprecher.
Ist ein Name unsicher, schreibe null. Verwende den Namen so, wie er im Gespräch genannt wird
(meist der Vorname). Jeder Name darf nur einmal vorkommen.

Antworte nur mit JSON in dieser Form, ohne weitere Erklärung:
{{{example}}}

Transkript:
{excerpt}"""


def build_excerpt(tr: Transcript, max_chars: int = 6000, per_speaker: int = 4) -> str:
    """Gesprächsausschnitt für die Namenssuche: der Anfang des Gesprächs (Vorstellungsrunde)
    plus die ersten Beiträge jedes Sprechers, falls jemand später dazukommt. Chronologisch."""
    segs = [s for s in tr.segments if s.text.strip()]
    chosen: set[int] = set()
    used = 0
    for i, s in enumerate(segs):           # Anfang des Gesprächs
        cost = len(s.text) + 20
        if used + cost > max_chars * 0.7:
            break
        chosen.add(i)
        used += cost
    counts: dict[int | None, int] = {}
    for i, s in enumerate(segs):           # erste Beiträge jedes Sprechers (und den Beitrag davor)
        if counts.get(s.speaker, 0) >= per_speaker:
            continue
        counts[s.speaker] = counts.get(s.speaker, 0) + 1
        for j in (i - 1, i):
            if j >= 0 and j not in chosen:
                cost = len(segs[j].text) + 20
                if used + cost > max_chars:
                    continue
                chosen.add(j)
                used += cost
    lines = []
    last = -1
    for i in sorted(chosen):
        if last >= 0 and i != last + 1:
            lines.append("[…]")
        s = segs[i]
        who = f"Sprecher {s.speaker + 1}" if s.speaker is not None else "Unbekannt"
        lines.append(f"[{fmt_time(s.start)}] {who}: {s.text.strip()}")
        last = i
    return "\n".join(lines)


def parse_answer(text: str, num_speakers: int) -> dict[int, str]:
    """JSON-Antwort des Modells lesen: {"1": "Anna", "2": null} → {0: "Anna"}."""
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {}
    try:
        data = json.loads(m.group(0))
    except ValueError:
        return {}
    if not isinstance(data, dict):
        return {}
    out: dict[int, str] = {}
    for key, val in data.items():
        num = re.search(r"\d+", str(key))
        if not num or not isinstance(val, str):
            continue
        idx = int(num.group(0)) - 1
        if 0 <= idx < num_speakers:
            out[idx] = val.strip()
    return out


def _has_word(text: str, word: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(word.lower())}(?!\w)", text.lower()) is not None


# Vorstellung: „ich bin (die) Anna“, „ich heiße …“, „mein Name ist …“, „hier ist/spricht …“,
# „Anna hier“, englisch „I'm …“, „my name is …“, „this is …“
_INTRO_BEFORE = re.compile(
    r"(?:ich\s+bin|ich\s+hei(?:ß|ss)e|mein\s+name\s+ist|hier\s+(?:ist|spricht)|ich\s+bin['’]s|"
    r"i\s+am|i['’]m|my\s+name\s+is|this\s+is)\s+"
    r"(?:(?:übrigens|auch|ja|eigentlich|heute|nämlich|also|wieder|actually|die|der|the|dr\.?|frau|herr|"
    r"mr\.?|ms\.?)\s+){0,3}$",
    re.I)


def _introduces(text: str, word: str) -> bool:
    for m in re.finditer(rf"(?<!\w){re.escape(word)}(?!\w)", text, re.I):
        before = text[max(0, m.start() - 40):m.start()]
        # Name direkt nach der Vorstellungsformel (bis zu zwei Wörter dazwischen, z. B. Vorname)
        if _INTRO_BEFORE.search(re.sub(r"(?:\b[A-ZÄÖÜ][\w.]*\s+){0,2}$", "", before)) or \
                _INTRO_BEFORE.search(before):
            return True
        if re.match(r"\s+hier\b", text[m.end():], re.I):   # „Anna hier“
            return True
    return False


def _supported(idx: int, name: str, segments) -> bool:
    """Belegt das Gespräch den Namen? Entweder stellt sich der Sprecher damit vor,
    oder jemand anderes nennt ihn und der Sprecher antwortet direkt danach (Anrede)."""
    words = [w for w in name.split(" ") if len(w.strip(".")) >= 3]
    if not words:
        return False
    for i, seg in enumerate(segments):
        if not any(_has_word(seg.text, w) for w in words):
            continue
        if seg.speaker == idx:
            if any(_introduces(seg.text, w) for w in words):
                return True
            continue
        nxt = next((s for s in segments[i + 1:] if s.speaker != seg.speaker), None)
        if nxt is not None and nxt.speaker == idx:
            return True
    return False


def validate(names: dict[int, str], segments) -> dict[int, str]:
    """Nur plausible, im Gespräch belegte und eindeutige Namen behalten."""
    plain = " ".join(s.text for s in segments)
    ok: dict[int, str] = {}
    for idx, name in names.items():
        name = re.sub(r"\s+", " ", name).strip(" ,:;!?\"'„“")
        if not name or len(name) > 40 or any(ch.isdigit() for ch in name):
            continue
        words = name.split(" ")
        if len(words) > 3 or any(w.lower().strip(".") in _NOT_NAMES for w in words):
            continue
        if not name[0].isupper():
            continue
        # jedes Namenswort muss als ganzes Wort im Gespräch vorkommen (nichts Erfundenes)
        if not all(_has_word(plain, w) for w in words):
            continue
        if not _supported(idx, name, segments):
            continue
        ok[idx] = name
    # gleicher Name bei mehreren Sprechern: unsicher → keiner bekommt ihn
    seen: dict[str, list[int]] = {}
    for idx, name in ok.items():
        seen.setdefault(name.lower(), []).append(idx)
    return {i: n for i, n in ok.items() if len(seen[n.lower()]) == 1}


def detect(tr: Transcript, summarizer, num_speakers: int,
           cancel: threading.Event | None = None) -> dict[int, str]:
    """Sprechernamen erkennen. Gibt {Sprecherindex: Name} nur für sichere Treffer zurück."""
    if num_speakers < 1 or not tr.segments:
        return {}
    excerpt = build_excerpt(tr)
    example = ", ".join(f'"{i + 1}": null' for i in range(num_speakers))
    msgs = [{"role": "system", "content": SYSTEM + summarizer.suffix},
            {"role": "user", "content": PROMPT.format(example=example, excerpt=excerpt)}]
    # Temperatur 0: gleiche Eingabe → gleiche Antwort, keine zufälligen Ausreißer
    answer = summarizer._chat(msgs, 200, cancel or threading.Event(), temperature=0.0)
    return validate(parse_answer(answer, num_speakers), tr.segments)
