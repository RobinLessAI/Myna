"""Zusammenfassung nach Vorlage mit einem lokalen Sprachmodell (llama.cpp).

Lange Transkripte, die nicht auf einmal ins Modell passen, werden in Teile
zerlegt: Zuerst werden pro Teil Notizen erstellt, danach wird aus den Notizen
die Zusammenfassung nach Vorlage geschrieben.
"""
from __future__ import annotations

import gc
import re
import threading
from pathlib import Path
from typing import Callable, Iterable

from . import hardware
from .templates import Template


class Cancelled(Exception):
    pass


SYSTEM_PROMPT = (
    "Du bist ein sorgfältiger Assistent für Protokolle und Zusammenfassungen. "
    "Du arbeitest ausschließlich mit den Informationen aus dem Transkript. "
    "Erfinde keine Namen, Zahlen, Termine oder Inhalte. Fehlt eine Information, "
    "schreibe „Nicht erwähnt“. Das Transkript wurde automatisch erstellt und kann "
    "Hörfehler enthalten – korrigiere offensichtliche Fehler stillschweigend. "
    "Antworte auf Deutsch, sofern die Vorlage nichts anderes verlangt, und formatiere "
    "mit Markdown (Überschriften, Stichpunkte, Tabellen). Schreibe keine Einleitung "
    "wie „Hier ist die Zusammenfassung“."
)

FINAL_PROMPT = (
    "Hier ist das Transkript:\n<transkript>\n{text}\n</transkript>\n\n"
    "Erstelle jetzt die Zusammenfassung. Halte dich genau an diese Vorlage:\n\n"
    "<vorlage>\n{template}\n</vorlage>\n\n"
    "Gib nur die fertige Zusammenfassung aus. Wiederhole nicht die Anweisungen der Vorlage."
)

FINAL_FROM_NOTES_PROMPT = (
    "Hier sind ausführliche Notizen zu einer langen Aufnahme, abschnittsweise in "
    "zeitlicher Reihenfolge:\n<notizen>\n{text}\n</notizen>\n\n"
    "Erstelle daraus jetzt die Zusammenfassung der gesamten Aufnahme. "
    "Halte dich genau an diese Vorlage:\n\n<vorlage>\n{template}\n</vorlage>\n\n"
    "Gib nur die fertige Zusammenfassung aus. Wiederhole nicht die Anweisungen der Vorlage."
)

NOTES_PROMPT = (
    "Hier ist Teil {i} von {n} eines längeren Transkripts:\n<transkript>\n{text}\n</transkript>\n\n"
    "Schreibe Notizen zu diesem Teil in knappen Stichpunkten (höchstens etwa {words} Wörter): "
    "alle Themen, Fakten, Zahlen, Namen, Entscheidungen, Aufgaben (mit Verantwortlichen und "
    "Fristen) und offene Fragen. Behalte die Reihenfolge bei. Keine Einleitung, keine Bewertung."
)

TokenFn = Callable[[str], None]     # gestreamter Text der Zusammenfassung
StatusFn = Callable[[str, float], None]  # (Statustext, Fortschritt 0..1)


class ThinkFilter:
    """Entfernt <think>…</think>-Blöcke, die manche Modelle (Qwen3) voranstellen."""

    def __init__(self) -> None:
        self.buf = ""
        self.state = "start"  # start -> (think) -> pass

    def feed(self, piece: str) -> str:
        if self.state == "pass":
            return piece
        self.buf += piece
        if self.state == "start":
            stripped = self.buf.lstrip()
            if not stripped:
                return ""
            if "<think>".startswith(stripped[:7]) and len(stripped) < 7:
                return ""  # könnte noch <think> werden – abwarten
            if stripped.startswith("<think>"):
                self.state = "think"
            else:
                self.state = "pass"
                out, self.buf = self.buf, ""
                return out
        if self.state == "think" and "</think>" in self.buf:
            rest = self.buf.split("</think>", 1)[1].lstrip()
            self.state = "pass"
            self.buf = ""
            return rest
        return ""

    def flush(self) -> str:
        out = self.buf if self.state != "think" else ""
        self.buf = ""
        return out


def strip_think(text: str) -> str:
    return re.sub(r"^\s*<think>.*?</think>\s*", "", text, flags=re.S)


def strip_echo(result: str, template_body: str) -> str:
    """Entfernt Anweisungszeilen der Vorlage, die das Modell vor der ersten Überschrift wiederholt."""
    tpl_lines = {ln.strip().rstrip(":").lower() for ln in template_body.splitlines() if ln.strip()}
    lines = result.splitlines()
    while lines and not lines[0].lstrip().startswith("#"):
        if lines[0].strip() and lines[0].strip().rstrip(":").lower() not in tpl_lines:
            break
        lines.pop(0)
    return "\n".join(lines).strip()


def split_by_tokens(text: str, max_tokens: int, count: Callable[[str], int]) -> list[str]:
    """Teilt Text an Zeilen-/Absatzgrenzen in Stücke von höchstens max_tokens."""
    units: list[str] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        if count(line) <= max_tokens:
            units.append(line)
            continue
        # sehr lange Zeile (Transkript ohne Zeitstempel): an Satzgrenzen, notfalls an Wörtern teilen
        piece = ""
        for sent in re.split(r"(?<=[.!?])\s+", line):
            for word_chunk in _split_words(sent, max_tokens, count):
                cand = f"{piece} {word_chunk}".strip()
                if piece and count(cand) > max_tokens:
                    units.append(piece)
                    piece = word_chunk
                else:
                    piece = cand
        if piece:
            units.append(piece)

    chunks: list[str] = []
    cur: list[str] = []
    cur_tokens = 0
    for u in units:
        t = count(u) + 1
        if cur and cur_tokens + t > max_tokens:
            chunks.append("\n".join(cur))
            cur, cur_tokens = [], 0
        cur.append(u)
        cur_tokens += t
    if cur:
        chunks.append("\n".join(cur))
    return chunks


def _split_words(sentence: str, max_tokens: int, count: Callable[[str], int]) -> Iterable[str]:
    if count(sentence) <= max_tokens:
        yield sentence
        return
    words, cur = sentence.split(), []
    for w in words:
        if cur and count(" ".join(cur + [w])) > max_tokens:
            yield " ".join(cur)
            cur = []
        cur.append(w)
    if cur:
        yield " ".join(cur)


class Summarizer:
    def __init__(self, model_path: str | Path, n_ctx: int = 8192, system_suffix: str = "",
                 llm=None) -> None:
        self.model_path = str(model_path)
        self.n_ctx = n_ctx
        self.system = SYSTEM_PROMPT + (system_suffix or "")
        self._llm = llm  # für Tests kann ein Ersatzobjekt übergeben werden

    # -- Modell -----------------------------------------------------------
    @property
    def llm(self):
        if self._llm is None:
            from llama_cpp import Llama

            self._llm = Llama(
                model_path=self.model_path,
                n_ctx=self.n_ctx,
                n_threads=hardware.worker_threads(),
                n_gpu_layers=-1,   # nutzt die Grafik (Apple Metal), falls vorhanden; sonst CPU
                verbose=False,
            )
        return self._llm

    def unload(self) -> None:
        self._llm = None
        gc.collect()

    def count_tokens(self, text: str) -> int:
        return len(self.llm.tokenize(text.encode("utf-8"), add_bos=False, special=False))

    # -- Erzeugen ---------------------------------------------------------
    def _generate(self, user_msg: str, max_tokens: int, cancel: threading.Event,
                  on_token: TokenFn | None = None) -> str:
        stream = self.llm.create_chat_completion(
            messages=[{"role": "system", "content": self.system},
                      {"role": "user", "content": user_msg}],
            max_tokens=max_tokens,
            temperature=0.3,
            top_p=0.9,
            top_k=40,
            repeat_penalty=1.05,
            stream=True,
        )
        filt = ThinkFilter()
        out: list[str] = []
        for part in stream:
            if cancel.is_set():
                raise Cancelled()
            piece = part["choices"][0].get("delta", {}).get("content") or ""
            if not piece:
                continue
            visible = filt.feed(piece)
            if visible:
                out.append(visible)
                if on_token:
                    on_token(visible)
        tail = filt.flush()
        if tail:
            out.append(tail)
            if on_token:
                on_token(tail)
        return strip_think("".join(out)).strip()

    def summarize(self, transcript: str, template: Template,
                  on_token: TokenFn | None = None, on_status: StatusFn | None = None,
                  cancel: threading.Event | None = None) -> str:
        cancel = cancel or threading.Event()
        status = on_status or (lambda *_: None)
        transcript = transcript.strip()
        if not transcript:
            raise ValueError("Das Transkript ist leer.")

        status("Sprachmodell wird geladen …", 0.0)
        max_out = min(3072, max(1024, self.n_ctx // 4))
        overhead = self.count_tokens(self.system + FINAL_PROMPT + template.body) + 64
        budget = self.n_ctx - max_out - overhead

        text = transcript
        from_notes = False
        round_no = 0
        while self.count_tokens(text) > budget:
            round_no += 1
            from_notes = True
            notes_out = min(2048, self.n_ctx // 4)
            # Abschnitte höchstens ~4x so lang wie die Notizen, damit nichts verloren geht
            chunk_budget = min(self.n_ctx - notes_out - self.count_tokens(self.system + NOTES_PROMPT) - 64,
                               notes_out * 4)
            chunks = split_by_tokens(text, chunk_budget, self.count_tokens)
            if round_no > 1 and len(chunks) <= 1:
                break  # nichts mehr zu verkleinern
            notes = []
            for i, chunk in enumerate(chunks, 1):
                status(f"Langes Transkript: Notizen zu Teil {i} von {len(chunks)} …",
                       (i - 1) / len(chunks) * 0.8)
                notes.append(f"### Abschnitt {i}\n" + self._generate(
                    NOTES_PROMPT.format(i=i, n=len(chunks), text=chunk, words=notes_out // 2),
                    notes_out, cancel))
            text = "\n\n".join(notes)
            if round_no >= 3:
                break

        status("Zusammenfassung wird geschrieben …", 0.85 if from_notes else 0.1)
        prompt = (FINAL_FROM_NOTES_PROMPT if from_notes else FINAL_PROMPT).format(
            text=text, template=template.body)
        result = strip_echo(self._generate(prompt, max_out, cancel, on_token), template.body)
        status("Fertig", 1.0)
        return result
