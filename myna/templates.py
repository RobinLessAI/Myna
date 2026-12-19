"""Vorlagen für Zusammenfassungen.

Jede Vorlage ist eine einfache Textdatei (.md) im Ordner
'Dokumente/Myna/Vorlagen'. Aufbau:

    ---
    name: Besprechungsprotokoll
    beschreibung: Für Team-Meetings
    ---
    (Anweisungen und Gliederung für die Zusammenfassung)
"""
from __future__ import annotations

import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import config


@dataclass
class Template:
    name: str
    description: str
    body: str
    path: Path | None = None

    def to_text(self) -> str:
        return f"---\nname: {self.name}\nbeschreibung: {self.description}\n---\n{self.body.strip()}\n"


def parse(text: str, path: Path | None = None) -> Template:
    name = path.stem if path else "Vorlage"
    desc = ""
    body = text
    m = re.match(r"^\ufeff?---\s*\n(.*?)\n---\s*\n?(.*)$", text, re.S)
    if m:
        body = m.group(2)
        for line in m.group(1).splitlines():
            key, _, val = line.partition(":")
            key = key.strip().lower()
            if key == "name" and val.strip():
                name = val.strip()
            elif key in ("beschreibung", "description"):
                desc = val.strip()
    return Template(name=name, description=desc, body=body.strip(), path=path)


def install_defaults(force: bool = False) -> None:
    """Kopiert die mitgelieferten Vorlagen beim ersten Start in den Benutzerordner."""
    src = config.resource_dir() / "vorlagen"
    dst = config.templates_dir()
    marker = dst / ".installiert"
    try:
        installed = [ln.strip() for ln in marker.read_text(encoding="utf-8").splitlines() if ln.strip()]
    except OSError:
        installed = []
    if not force and installed[:1] == [config.APP_VERSION]:
        return
    # Erster Start oder neue Programmversion: fehlende Vorlagen ergänzen. Vorlagen, die schon einmal
    # installiert waren und vom Benutzer gelöscht wurden, kommen nicht zurück.
    known = set(installed[1:]) if installed else set()
    for f in sorted(src.glob("*.md")):
        target = dst / f.name
        if force or (not target.exists() and f.name not in known):
            shutil.copyfile(f, target)
        known.add(f.name)
    marker.write_text("\n".join([config.APP_VERSION, *sorted(known)]), encoding="utf-8")


def load_all() -> list[Template]:
    install_defaults()
    result = []
    for f in sorted(config.templates_dir().glob("*.md")):
        try:
            result.append(parse(f.read_text(encoding="utf-8"), f))
        except (OSError, UnicodeDecodeError):
            continue
    return result


def safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|]+', "", name).strip() or "Vorlage"
    return cleaned[:80]


def save(t: Template) -> Path:
    path = t.path or (config.templates_dir() / f"{safe_filename(t.name)}.md")
    path.write_text(t.to_text(), encoding="utf-8")
    t.path = path
    return path


def delete(t: Template) -> None:
    if t.path and t.path.exists():
        t.path.unlink()
