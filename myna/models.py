"""Modellkatalog und einmaliger Download der KI-Modelle.

Das ist die EINZIGE Stelle im Programm, die eine Internetverbindung nutzt –
und auch nur, wenn der Benutzer den Download ausdrücklich startet.
"""
from __future__ import annotations

import json
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import config

HF_BASE = "https://huggingface.co"
DONE_MARKER = ".vollstaendig"

ProgressFn = Callable[[int, int, str], None]  # (bytes_fertig, bytes_gesamt, text)


class DownloadCancelled(Exception):
    pass


# ---------------------------------------------------------------------------
# Katalog
# ---------------------------------------------------------------------------
def load_catalog() -> dict:
    """Lädt models.json – eine Kopie im Datenordner hat Vorrang (für Anpassungen)."""
    custom = config.data_dir() / "models.json"
    path = custom if custom.exists() else config.resource_dir() / "models.json"
    return json.loads(path.read_text(encoding="utf-8"))


@dataclass
class Profile:
    key: str
    label: str
    description: str
    whisper_key: str
    llm_key: str
    n_ctx: int
    whisper: dict
    llm: dict

    @property
    def total_size_gb(self) -> float:
        return float(self.whisper.get("size_gb", 0)) + float(self.llm.get("size_gb", 0))


def get_profile(key: str, catalog: dict | None = None) -> Profile:
    cat = catalog or load_catalog()
    p = cat["profiles"][key]
    return Profile(
        key=key,
        label=p["label"],
        description=p.get("description", ""),
        whisper_key=p["whisper"],
        llm_key=p["llm"],
        n_ctx=int(p.get("n_ctx", 8192)),
        whisper=cat["whisper"][p["whisper"]],
        llm=cat["llm"][p["llm"]],
    )


def list_profiles() -> list[Profile]:
    cat = load_catalog()
    return [get_profile(k, cat) for k in cat["profiles"]]


# ---------------------------------------------------------------------------
# Lokale Pfade
# ---------------------------------------------------------------------------
def whisper_path(whisper_key: str) -> Path:
    return config.models_dir() / "whisper" / whisper_key


def llm_path(llm: dict) -> Path:
    return config.models_dir() / "llm" / llm["file"]


def whisper_installed(whisper_key: str) -> bool:
    return (whisper_path(whisper_key) / DONE_MARKER).exists()


def llm_installed(llm: dict) -> bool:
    p = llm_path(llm)
    return p.exists() and p.stat().st_size > 10_000_000


def speaker_model(catalog: dict | None = None) -> dict | None:
    cat = catalog or load_catalog()
    key = cat.get("speaker_model")
    return cat.get("speaker", {}).get(key) if key else None


def speaker_path(model: dict | None = None) -> Path | None:
    model = model or speaker_model()
    return config.models_dir() / "sprecher" / model["file"] if model else None


def speaker_installed() -> bool:
    p = speaker_path()
    return bool(p and p.exists() and p.stat().st_size > 1_000_000)


def profile_installed(profile: Profile) -> bool:
    return whisper_installed(profile.whisper_key) and llm_installed(profile.llm)


# ---------------------------------------------------------------------------
# Download
# ---------------------------------------------------------------------------
def _session():
    import requests  # erst hier importieren – wird nur für den Download gebraucht

    s = requests.Session()
    s.headers["User-Agent"] = f"{config.APP_NAME}/{config.APP_VERSION}"
    return s


def _repo_files(session, repo: str) -> list[tuple[str, int]]:
    """Liste (Dateiname, Größe) aller Dateien eines Modell-Repositorys."""
    r = session.get(f"{HF_BASE}/api/models/{repo}/tree/main", timeout=30)
    r.raise_for_status()
    files = []
    for item in r.json():
        if item.get("type") != "file":
            continue
        name = item["path"]
        if name.startswith(".") or name.lower().endswith((".md", ".gitattributes")):
            continue
        size = (item.get("lfs") or {}).get("size") or item.get("size") or 0
        files.append((name, int(size)))
    return files


def _download_file(session, url: str, target: Path, expected: int,
                   progress: Callable[[int], None], cancel: threading.Event) -> None:
    """Lädt eine Datei mit Fortsetzungs-Unterstützung (abgebrochene Downloads gehen weiter)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and (expected == 0 or target.stat().st_size == expected):
        progress(target.stat().st_size)
        return
    part = target.with_name(target.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    with session.get(url, stream=True, timeout=60, headers=headers, allow_redirects=True) as r:
        if r.status_code == 416:  # schon vollständig
            have = part.stat().st_size
        else:
            r.raise_for_status()
            if have and r.status_code != 206:  # Server unterstützt kein Fortsetzen
                have = 0
            mode = "ab" if have else "wb"
            progress(have)
            with open(part, mode) as fh:
                for chunk in r.iter_content(chunk_size=1024 * 1024):
                    if cancel.is_set():
                        raise DownloadCancelled()
                    if chunk:
                        fh.write(chunk)
                        have += len(chunk)
                        progress(have)
    if expected and part.stat().st_size != expected:
        raise IOError(f"Download unvollständig: {target.name}")
    part.replace(target)


def download_profile(profile: Profile, on_progress: ProgressFn,
                     cancel: threading.Event | None = None) -> None:
    """Lädt alle fehlenden Modelle eines Profils herunter."""
    cancel = cancel or threading.Event()
    session = _session()
    jobs: list[tuple[str, Path, int, str]] = []  # (url, ziel, größe, beschriftung)

    if not whisper_installed(profile.whisper_key):
        repo = profile.whisper["repo"]
        for name, size in _repo_files(session, repo):
            jobs.append((f"{HF_BASE}/{repo}/resolve/main/{name}",
                         whisper_path(profile.whisper_key) / name, size,
                         "Transkriptionsmodell"))

    if not llm_installed(profile.llm):
        repo, fname = profile.llm["repo"], profile.llm["file"]
        size = next((s for n, s in _repo_files(session, repo) if n == fname), None)
        if size is None:
            raise FileNotFoundError(f"Datei {fname} nicht in {repo} gefunden – bitte models.json prüfen.")
        jobs.append((f"{HF_BASE}/{repo}/resolve/main/{fname}", llm_path(profile.llm), size,
                     "Zusammenfassungsmodell"))

    try:
        jobs += _speaker_jobs(session)
    except Exception:  # noqa: BLE001 – Sprechererkennung ist optional
        pass
    _run_jobs(session, jobs, on_progress, cancel)
    if jobs and not whisper_installed(profile.whisper_key):
        (whisper_path(profile.whisper_key) / DONE_MARKER).write_text("ok", encoding="utf-8")
    on_progress(1, 1, "Fertig")


def _speaker_jobs(session) -> list[tuple[str, Path, int, str]]:
    spk = speaker_model()
    if not spk or speaker_installed():
        return []
    size = next((s for n, s in _repo_files(session, spk["repo"]) if n == spk["file"]), 0)
    return [(f"{HF_BASE}/{spk['repo']}/resolve/main/{spk['file']}", speaker_path(spk), size,
             "Modell für die Sprechererkennung")]


def download_speaker(on_progress: ProgressFn, cancel: threading.Event | None = None) -> None:
    """Lädt nur das Modell für die Sprechererkennung (falls es fehlt)."""
    session = _session()
    _run_jobs(session, _speaker_jobs(session), on_progress, cancel or threading.Event())
    on_progress(1, 1, "Fertig")


def _run_jobs(session, jobs, on_progress: ProgressFn, cancel: threading.Event) -> None:
    total = sum(j[2] for j in jobs) or 1
    finished = 0
    for url, target, size, label in jobs:
        def prog(n: int, _base=finished, _label=label) -> None:
            on_progress(_base + n, total, _label)

        _download_file(session, url, target, size, prog, cancel)
        finished += size
