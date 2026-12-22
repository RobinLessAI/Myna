"""Zentrale Einstellungen, Pfade und gespeicherte Benutzereinstellungen."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from platformdirs import user_data_dir, user_documents_dir

# ---------------------------------------------------------------------------
# Name und Version – hier anpassen, wenn das Programm umbenannt werden soll.
# ---------------------------------------------------------------------------
APP_NAME = "Myna"
APP_VERSION = "1.0.0"
APP_AUTHOR = "Robin Weniger"  # wird für den Datenordner unter Windows verwendet
BUNDLE_ID = "de.robinweniger.myna"  # macOS; muss zu packaging/myna.spec passen
APP_TAGLINE = "Transkription und Zusammenfassung, komplett offline"

# Herstellerangaben (Fenster „Information“)
MANUFACTURER = "Robin Weniger, Digitale Weiterbildungen"
MANUFACTURER_ADDRESS = "Klosterstr. 6, 59457 Werl"
MANUFACTURER_WEB = "https://www.robinweniger.de"
MANUFACTURER_MAIL = "kontakt@robinweniger.de"


def resource_dir() -> Path:
    """Ordner mit mitgelieferten Dateien (Vorlagen, models.json).

    Funktioniert sowohl im Entwicklungsmodus als auch im fertigen,
    mit PyInstaller gebauten Programm.
    """
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def data_dir() -> Path:
    """Interner Datenordner (Modelle, Einstellungen)."""
    override = os.environ.get("MYNA_DATA_DIR")
    p = Path(override) if override else Path(user_data_dir(APP_NAME, APP_AUTHOR))
    p.mkdir(parents=True, exist_ok=True)
    return p


def models_dir() -> Path:
    p = data_dir() / "modelle"
    p.mkdir(parents=True, exist_ok=True)
    return p


def user_folder() -> Path:
    """Sichtbarer Ordner in 'Dokumente' – hier liegen die Vorlagen."""
    override = os.environ.get("MYNA_USER_DIR")
    p = Path(override) if override else Path(user_documents_dir()) / APP_NAME
    p.mkdir(parents=True, exist_ok=True)
    return p


def templates_dir() -> Path:
    p = user_folder() / "Vorlagen"
    p.mkdir(parents=True, exist_ok=True)
    return p


def recordings_dir() -> Path:
    """Sichtbarer Ordner für Aufnahmen aus dem Programm."""
    p = user_folder() / "Aufnahmen"
    p.mkdir(parents=True, exist_ok=True)
    return p


def archive_dir() -> Path:
    """Interner Ordner mit den Archiv-Einträgen (Transkript, Sprecher, Zusammenfassung)."""
    p = data_dir() / "archiv"
    p.mkdir(parents=True, exist_ok=True)
    return p


def settings_file() -> Path:
    return data_dir() / "einstellungen.json"


DEFAULT_SETTINGS: dict = {
    "profile": None,            # "kompakt" | "standard" | "stark" – None = noch nicht eingerichtet
    "language": "de",           # Sprache der Aufnahme ("auto" = automatisch erkennen)
    "template": "Besprechungsprotokoll",
    "timestamps": True,
    "speakers": "auto",         # "auto" | "2" … "5" | "off"
    "auto_names": True,         # Namen aus Vorstellung/Anrede automatisch vergeben
    "sidebar_open": True,
    "last_dir": "",
}


def load_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    try:
        data = json.loads(settings_file().read_text(encoding="utf-8"))
        if isinstance(data, dict):
            s.update(data)
    except (OSError, ValueError):
        pass
    return s


def save_settings(s: dict) -> None:
    """Speichert atomar: Ein Absturz beim Schreiben hinterlässt nie eine halbe Datei."""
    target = settings_file()
    tmp = target.with_name(target.name + ".tmp")
    try:
        tmp.write_text(json.dumps(s, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, target)
    except OSError:
        import traceback
        traceback.print_exc()   # z. B. Festplatte voll – Programm läuft trotzdem weiter


def force_offline() -> None:
    """Sorgt dafür, dass keine Bibliothek heimlich ins Internet geht."""
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["DO_NOT_TRACK"] = "1"
