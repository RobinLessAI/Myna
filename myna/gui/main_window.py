"""Hauptfenster: Seitenleiste + Seiten. Hält den Zustand und verbindet Oberfläche und Hintergrund-Arbeit."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import traceback
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QMainWindow, QMessageBox, QProgressDialog,
                               QStackedWidget, QVBoxLayout, QWidget)

from .. import archive, config, exporter, models, templates
from ..player import Player
from ..templates import Template
from ..transcriber import Transcript, fmt_time
from . import icons
from .archive_view import ArchiveView
from .chat_view import ChatView
from .info_dialog import InfoDialog
from .player_bar import PlayerBar
from .record_view import RecordView
from .settings_view import SettingsView
from .setup_dialog import SetupDialog
from .sidebar import Sidebar
from .templates_view import TemplatesView
from .widgets import Toast
from .work_view import CUSTOM, WorkView, fill_templates
from .workers import AskWorker, DownloadWorker, PipelineWorker

LLM_IDLE_MS = 10 * 60 * 1000  # Sprachmodell nach 10 Min. ohne Nutzung aus dem Speicher nehmen

MEDIA_EXT = ("mp3", "wav", "m4a", "mp4", "mov", "mkv", "webm", "ogg", "opus", "flac",
             "aac", "wma", "aiff", "aif", "m4v", "avi", "3gp", "amr")
MEDIA_FILTER = "Audio/Video (" + " ".join(f"*.{e}" for e in MEDIA_EXT) + ");;Alle Dateien (*)"

PAGES = ["work", "archive", "record", "chat", "templates", "settings"]
LANG_NAMES = {"de": "Deutsch", "en": "Englisch", "fr": "Französisch", "es": "Spanisch", "it": "Italienisch",
              "nl": "Niederländisch", "pl": "Polnisch", "pt": "Portugiesisch", "tr": "Türkisch",
              "ru": "Russisch", "uk": "Ukrainisch", "ar": "Arabisch"}


class MainWindow(QMainWindow):
    _play_done = Signal(str, object)   # Pfad, Fehlertext (aus dem Abspiel-Thread)

    def __init__(self):
        super().__init__()
        self.settings = config.load_settings()
        templates.install_defaults()
        # ---- Zustand ----------------------------------------------------
        self.entries: list[archive.Entry] = archive.list_entries()
        self.entry: archive.Entry | None = None
        self.page = "work"
        self.file: str | None = None
        self.file_owned = False            # True = Aufnahme aus dem Programm
        self.transcript: Transcript | None = None
        self.live_lines: list[tuple[float, str]] = []
        self.phase = "idle"                # idle | tr | spk | sum | done
        self.progress = 0.0
        self.status_text = ""
        self.worker: PipelineWorker | AskWorker | None = None
        self.worker_kind: str | None = None
        self.seg = "tr"
        self.panel_open = False
        self.speaker_version = 0
        self.playing_speaker: int | None = None
        self.sample_idx: dict[int, int] = {}
        self.merges: list[tuple] = []      # zusammengeführte Sprecher, für „Rückgängig“
        self.summary_md = ""
        self.summary_label = ""
        self._pending: archive.Entry | None = None
        self._prev_summary: tuple[str, str] | None = None   # wird bei Abbruch wiederhergestellt
        self._summary_done = False
        self._run_template_label = ""
        self._summary_dirty = False
        self._summ = None                  # geladenes Sprachmodell (wird weiterverwendet)
        self._summ_key = None
        self.player = Player()
        self._play_path: str | None = None
        self._play_done.connect(self._on_play_done)

        self._idle_timer = QTimer(self, singleShot=True, interval=LLM_IDLE_MS)
        self._idle_timer.timeout.connect(self.release_llm)
        self._render_timer = QTimer(self, singleShot=True, interval=150)
        self._render_timer.timeout.connect(lambda: self.work.show_summary(self.summary_md, True))
        self._save_timer = QTimer(self, singleShot=True, interval=500)
        self._save_timer.timeout.connect(self._save_entry)

        self.setWindowTitle(config.APP_NAME)
        self.setWindowIcon(icons.logo_icon())
        self.resize(1240, 820)
        self.setMinimumSize(960, 640)
        self._build()
        self._reload_templates()
        self.refresh_all()
        self.navigate("work")

    # ================================================================ Aufbau
    def _build(self) -> None:
        central = QWidget()
        lay = QHBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.sidebar = Sidebar(bool(self.settings.get("sidebar_open", True)))
        self.sidebar.navigate.connect(self.navigate)
        self.sidebar.new_doc.connect(self.new_doc)
        self.sidebar.open_entry.connect(self.open_entry)
        self.sidebar.show_info.connect(lambda: InfoDialog(self).exec())
        self.sidebar.toggled.connect(lambda on: self.set_option("sidebar_open", on))
        lay.addWidget(self.sidebar)

        self.stack = QStackedWidget()
        self.work = WorkView(self)
        self.archive_view = ArchiveView(self)
        self.record = RecordView(self)
        self.chat = ChatView(self)
        self.templates_view = TemplatesView(self)
        self.settings_view = SettingsView(self)
        self.player_bar = PlayerBar(self)
        for w in (self.work, self.archive_view, self.record, self.chat, self.templates_view, self.settings_view):
            self.stack.addWidget(w)
        right = QVBoxLayout()
        right.setSpacing(0)
        right.addWidget(self.stack, 1)
        right.addWidget(self.player_bar)
        lay.addLayout(right, 1)
        self.setCentralWidget(central)
        self.toast_w = Toast(central)

        self.player_bar.changed.connect(self._on_player_changed)
        self.record.starting.connect(self._on_recording_starting)
        self.record.started.connect(self._on_recording_started)
        self.record.finished.connect(self._on_recording_saved)
        self.record.tick.connect(self.sidebar.set_recording)
        self.chat.ask.connect(self._ask)

        QShortcut(QKeySequence.Open, self, activated=lambda: self.choose_file(None))
        QShortcut(QKeySequence.New, self, activated=self.new_doc)

    # ============================================================ Anzeige
    def refresh_all(self) -> None:
        self.sidebar.set_recents(self.entries)
        p = self.current_profile()
        self.sidebar.set_profile_name(p.label if p else "")
        self.work.refresh()
        self.chat.refresh()
        self.record.set_locked(self.busy)
        if self.page == "archive":
            self.archive_view.refresh()
        elif self.page == "settings":
            self.settings_view.refresh()

    def toast(self, text: str) -> None:
        self.toast_w.show_text(text, bottom=self.player_bar.height() if self.player_bar.isVisible() else 0)

    def navigate(self, page: str) -> None:
        if page not in PAGES:
            return
        if page != "work":
            self.stop_sample()
        self.page = page
        self.stack.setCurrentIndex(PAGES.index(page))
        self.sidebar.set_current(page, self.entry.id if (page == "work" and self.entry) else None)
        if page == "archive":
            self.archive_view.refresh()
        elif page == "settings":
            self.settings_view.refresh()
        elif page == "templates":
            self.templates_view.refresh()
        elif page == "chat":
            self.chat.refresh()
        elif page == "record":
            self.record.sync()
            self.record.prepare_permission()
        elif page == "work":
            self.work.refresh()

    @property
    def busy(self) -> bool:
        return self.worker is not None

    @property
    def recording(self) -> bool:
        return self.record.active if hasattr(self, "record") else False

    # ============================================================ Dokument
    def _reset_doc(self) -> None:
        self.stop_sample()
        self._flush_summary_edit()
        if self._save_timer.isActive():     # noch nicht gespeicherte Sprechernamen
            self._save_timer.stop()
            self._save_entry()
        self.entry = None
        self.file = None
        self.file_owned = False
        self.transcript = None
        self.live_lines = []
        self.phase = "idle"
        self.progress = 0.0
        self.seg = "tr"
        self.panel_open = False
        self.sample_idx = {}
        self.merges = []
        self.speaker_version += 1
        self.summary_md = ""
        self.summary_label = ""
        self.work.show_summary("")
        self.chat.clear()

    def new_doc(self) -> None:
        if self.busy:
            self.toast("⚠  Bitte warten, bis die laufende Verarbeitung fertig ist.")
            self.navigate("work")
            return
        self._reset_doc()
        self.navigate("work")

    def choose_file(self, path: str | None) -> None:
        if self.busy or self.recording:
            return
        if path is None:
            start = self.settings.get("last_dir") or str(config.user_folder())
            path, _ = QFileDialog.getOpenFileName(self, "Audio- oder Videodatei wählen", start, MEDIA_FILTER)
            if not path:
                return
        self._reset_doc()
        self.file = path
        self.settings["last_dir"] = str(Path(path).parent)
        config.save_settings(self.settings)
        self.navigate("work")

    def open_entry(self, eid: str) -> None:
        if self.busy and not (self.entry and self.entry.id == eid):
            self.toast("⚠  Während einer Verarbeitung kann kein anderer Eintrag geöffnet werden.")
            return
        if self.entry and self.entry.id == eid:
            self.navigate("work")
            return
        e = archive.load(eid)
        if e is None:
            self.toast("⚠  Der Eintrag konnte nicht geladen werden.")
            self._reload_entries()
            return
        self._reset_doc()
        self.entry = e
        self.file = e.source or None
        self.file_owned = e.owned_audio
        try:
            self.transcript = e.get_transcript()
        except Exception:  # noqa: BLE001 – beschädigter Eintrag
            traceback.print_exc()
            self.transcript = None
            self.toast("⚠  Das Transkript dieses Eintrags ist beschädigt.")
        self.summary_md = e.summary_md
        self.summary_label = e.summary_template
        self.phase = "done" if self.transcript else "idle"
        tr = self.transcript
        self.panel_open = bool(tr and tr.has_speakers and not any(n.strip() for n in tr.speaker_names))
        self.work.show_summary(self.summary_md)
        self.navigate("work")

    def rename_entry(self, e: archive.Entry, name: str) -> None:
        archive.rename(e, name)
        if self.entry and self.entry.id == e.id:
            self.entry.name = e.name
        self.player_bar.rename(e)
        self._reload_entries()
        self.toast(f"Umbenannt in „{e.name}“")

    def delete_entry(self, e: archive.Entry) -> None:
        if self.entry and self.entry.id == e.id:
            if self.busy:
                self.toast("⚠  Der Eintrag wird gerade verarbeitet.")
                return
            self._reset_doc()
        if self.player_bar.entry_id == e.id:
            self.player_bar.unload()        # Windows löscht keine Datei, die noch offen ist
        archive.delete(e)
        self._reload_entries()
        self.toast(f"„{e.name}“ gelöscht")

    def _reload_entries(self) -> None:
        self.entries = archive.list_entries()
        self.refresh_all()
        if self.page == "work":
            self.sidebar.set_current("work", self.entry.id if self.entry else None)

    def _save_entry(self) -> None:
        if self.entry:
            if self.transcript:
                self.entry.set_transcript(self.transcript)
            self._archive_save(self.entry)
            for i, e in enumerate(self.entries):
                if e.id == self.entry.id:
                    self.entries[i] = self.entry

    def _archive_save(self, e: archive.Entry) -> bool:
        try:
            archive.save(e)
            return True
        except OSError as err:
            traceback.print_exc()
            self.toast(f"⚠  Konnte nicht im Archiv speichern ({err.strerror or err}). Ist die Festplatte voll?")
            return False

    # ======================================================== Einstellungen
    def set_option(self, key: str, value) -> None:
        self.settings[key] = value
        config.save_settings(self.settings)
        if key == "timestamps":
            self.work.render_transcript()
        elif key in ("speakers", "language"):
            self.work.refresh()
            if self.page == "settings":
                self.settings_view.refresh()

    def set_template(self, name) -> None:
        if not name:
            return
        self.settings["template"] = name
        config.save_settings(self.settings)
        self.work.refresh()

    def set_custom(self, text: str, _source=None) -> None:
        self.settings["custom_prompt"] = text
        config.save_settings(self.settings)
        self.work.refresh()

    def _reload_templates(self) -> None:
        all_t = templates.load_all()
        sel = self.settings.get("template")
        if sel != CUSTOM and sel not in {t.name for t in all_t}:
            sel = all_t[0].name if all_t else CUSTOM
            self.settings["template"] = sel
            config.save_settings(self.settings)
        fill_templates(self.work.tpl, all_t, sel)
        fill_templates(self.work.sum_tpl, all_t, sel)

    def templates_changed(self) -> None:
        self._reload_templates()
        self.work.refresh()

    def open_folder(self, path) -> None:
        Path(path).mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # ------------------------------------------------------------- Profil
    def current_profile(self) -> models.Profile | None:
        key = self.settings.get("profile")
        try:
            return models.get_profile(key) if key else None
        except KeyError:
            return None

    def ensure_setup(self) -> bool:
        p = self.current_profile()
        if p and models.profile_installed(p):
            return True
        return self._setup(None)

    def change_profile(self, key: str) -> None:
        if self.busy or self.recording:
            return
        p = models.get_profile(key)
        if key == self.settings.get("profile") and models.profile_installed(p):
            return
        if models.profile_installed(p):
            self.release_llm()
            self.set_option("profile", key)
            self.refresh_all()
            self.settings_view.refresh()
            self.toast(f"Profil „{p.label}“ ist jetzt aktiv")
            return
        self._setup(key)

    def _setup(self, preselect: str | None) -> bool:
        if self.busy:
            return False
        self.release_llm()
        dlg = SetupDialog(self.settings.get("profile"), self, preselect=preselect)
        ok = bool(dlg.exec() and dlg.selected_profile)
        if ok:
            self.settings["profile"] = dlg.selected_profile
            config.save_settings(self.settings)
        self.refresh_all()
        if self.page == "settings":
            self.settings_view.refresh()
        return ok

    def download_speaker_model(self) -> None:
        if self.busy:
            return
        dlg = QProgressDialog("Verbinde mit Download-Server …", "Abbrechen", 0, 1000, self)
        dlg.setWindowTitle("Sprechererkennung herunterladen")
        dlg.setWindowModality(Qt.WindowModal)
        dlg.setMinimumDuration(0)
        w = DownloadWorker(None, self)
        result = {}

        def prog(done, total, text):
            dlg.setValue(int(done / max(total, 1) * 1000))
            dlg.setLabelText(f"Lade {text} …")

        w.progress.connect(prog)
        w.failed.connect(lambda m: result.setdefault("err", m))
        w.finished.connect(dlg.reset)
        dlg.canceled.connect(w.cancel)
        w.start()
        dlg.exec()
        w.wait()
        if "err" in result:
            QMessageBox.warning(self, config.APP_NAME, result["err"])
        elif models.speaker_installed():
            self.toast("Sprechererkennung ist installiert")
        self.refresh_all()
        self.settings_view.refresh()

    # ============================================================ Verarbeitung
    def _template(self) -> tuple[Template | None, str]:
        name = self.settings.get("template")
        if name == CUSTOM:
            text = (self.settings.get("custom_prompt") or "").strip()
            return (Template("Eigene Anweisung", "", text) if text else None), "Eigene Anweisung"
        t = next((t for t in templates.load_all() if t.name == name), None)
        return t, name or ""

    def run(self, transcribe: bool, summarize: bool) -> None:
        if self.busy or self.recording:
            return
        if transcribe and not self.file:
            self.choose_file(None)
            if not self.file:
                return
        if transcribe and not Path(self.file).exists():
            QMessageBox.warning(self, config.APP_NAME, f"Die Datei wurde nicht gefunden:\n{self.file}")
            return
        if not transcribe and self.transcript is None:
            return
        if not self.ensure_setup():
            return
        template, label = self._template() if summarize else (None, "")
        if summarize and template is None:
            QMessageBox.information(self, config.APP_NAME,
                                    "Bitte zuerst eine eigene Anweisung eingeben."
                                    if self.settings.get("template") == CUSTOM else "Bitte zuerst eine Vorlage wählen.")
            return
        self.stop_sample()
        self._flush_summary_edit()
        profile = self.current_profile()
        speakers = self.settings.get("speakers", "auto")
        samples_dir = None
        if transcribe:
            self.release_llm()   # Arbeitsspeicher für die Transkription freimachen
            self._prev_summary = None
            self._pending = archive.new_entry(self.file, self.file_owned)
            samples_dir = self._pending.samples_dir
            self.transcript = None
            self.live_lines = []
            self.summary_md = ""
            self.summary_label = ""
            self.work.show_summary("")
            self.sample_idx = {}
            self.merges = []
            self.speaker_version += 1
            self.chat.clear()
            self.seg = "tr"
            self.phase = "tr"
        else:
            self._prev_summary = (self.summary_md, self.summary_label)
            self.summary_md = ""
            self.work.show_summary("")
            self.seg = "sum"
            self.phase = "sum"
        self._run_template_label = label
        self._summary_dirty = False
        self._summary_done = False

        timestamps = bool(self.settings.get("timestamps", True))
        w = PipelineWorker(
            profile, audio_path=self.file if transcribe else None,
            transcript_text=None if transcribe else self.transcript.text(timestamps),
            template=template, language=self.settings.get("language", "de"), timestamps=timestamps,
            summarizer=self.get_summarizer() if summarize else None,
            speakers=speakers if transcribe else "off", samples_dir=samples_dir,
            auto_names=transcribe and bool(self.settings.get("auto_names", True)), parent=self)
        w.status.connect(self._on_status)
        w.progress.connect(self._on_progress)
        w.segment.connect(self._on_segment)
        w.transcript_ready.connect(self._on_transcript)
        w.speakers_ready.connect(self._on_speakers)
        w.names_ready.connect(self._on_names)
        w.summary_token.connect(self._on_token)
        w.summary_ready.connect(self._on_summary)
        w.failed.connect(self._on_failed)
        w.cancelled.connect(lambda: self.toast("Abgebrochen"))
        w.finished.connect(self._on_finished)
        self.worker, self.worker_kind = w, "pipeline"
        self.progress = 0.0
        self.status_text = "Wird vorbereitet …"
        w.start()
        self.navigate("work")
        self.refresh_all()

    def cancel(self) -> None:
        if self.worker:
            self.status_text = "Wird abgebrochen …"
            self.work.meta.setText(self.status_text)
            self.worker.cancel()
            self.chat.refresh()

    def _on_status(self, text: str) -> None:
        self.status_text = text
        if text.startswith("Sprecher"):
            self.phase = "spk"
        self.work.meta.setText(self.doc_meta())

    def _on_progress(self, p: float) -> None:
        self.progress = p
        self.work.busy_lbl.setText(f"{int(p * 100)} %")
        self.work.bar.setValue(int(p * 1000))

    def _on_segment(self, start: float, text: str) -> None:
        first = not self.live_lines
        self.live_lines.append((start, text))
        if first:
            self.work.refresh()
        else:
            self.work.render_transcript_later()

    def _on_transcript(self, tr: Transcript) -> None:
        self.transcript = tr
        self.live_lines = []
        e = self._pending
        if e is not None:
            e.set_transcript(tr)
            e.samples = []
            e.summary_md, e.summary_template, e.summary_names = "", "", []
            self.entry = e
            self._pending = None
            self._archive_save(e)
            self.entries = [x for x in self.entries if x.id != e.id]
            self.entries.insert(0, e)
            self.sidebar.set_recents(self.entries)
            if self.page == "work":
                self.sidebar.set_current("work", e.id)
        self.work.refresh()

    def _on_speakers(self, tr: Transcript, samples) -> None:
        self.transcript = tr
        if self.entry:
            self.entry.samples = [[asdict(s) for s in lst] for lst in samples]
            self._save_entry()
        self.speaker_version += 1
        self.panel_open = True
        self.work.refresh()

    def _on_names(self, tr: Transcript) -> None:
        """Die KI hat Namen aus Vorstellung/Anrede erkannt."""
        self.transcript = tr
        self._save_entry()
        self.speaker_version += 1
        found = [tr.speaker_names[i] for i in tr.auto_names if i < len(tr.speaker_names)]
        if found:
            self.toast("Namen erkannt: " + ", ".join(found))
        self.work.refresh()

    def review_auto_names(self) -> None:
        """Banner „Namen prüfen“: Sprecherkarten öffnen, Hinweis gilt als gesehen."""
        if self.transcript:
            self.transcript.auto_names = []
            self._save_entry()
        self.set_seg("tr")
        self.set_panel(True)

    def _on_token(self, tok: str) -> None:
        if not self.summary_md and self.phase != "sum":
            self.phase = "sum"
            if not (self.seg == "tr" and self.panel_open and self.transcript and self.transcript.has_speakers):
                self.seg = "sum"
            self.work.refresh()
        self.summary_md += tok
        if not self._render_timer.isActive():
            self._render_timer.start()

    def _on_summary(self, md: str) -> None:
        self._render_timer.stop()
        self._summary_done = True
        self.summary_md = md
        self.summary_label = self._run_template_label
        self.work.show_summary(md)
        if self.entry:
            self.entry.summary_md = md
            self.entry.summary_template = self.summary_label
            self.entry.summary_names = self._names()
            self._save_entry()

    def _on_failed(self, msg: str) -> None:
        QMessageBox.critical(self, config.APP_NAME, msg)

    def _on_finished(self) -> None:
        kind = self.worker_kind
        self.worker, self.worker_kind = None, None
        if self._pending is not None:   # abgebrochen, bevor das Transkript fertig war
            shutil.rmtree(self._pending.folder, ignore_errors=True)
            self._pending = None
            self.live_lines = []
        if kind == "pipeline":
            self._render_timer.stop()
            if not self._summary_done:
                # abgebrochen oder Fehler: halbe Zusammenfassung verwerfen, vorherige wiederherstellen
                self.summary_md, self.summary_label = self._prev_summary or ("", "")
                if self.seg == "sum" and not self.summary_md:
                    self.seg = "tr"
            self._prev_summary = None
            self.phase = "done" if self.transcript else "idle"
            self.work.show_summary(self.summary_md)
        self.progress = 0.0
        self.status_text = ""
        if self._summ is not None:
            self._idle_timer.start()
        self.refresh_all()

    # ------------------------------------------------------- Sprachmodell
    def get_summarizer(self):
        """Sprachmodell für das aktuelle Profil (wird im Hintergrund-Thread erst bei Bedarf geladen)."""
        from ..summarizer import Summarizer

        p = self.current_profile()
        key = (p.key, p.llm["file"], p.n_ctx)
        if self._summ is None or self._summ_key != key:
            self.release_llm()
            self._summ = Summarizer(models.llm_path(p.llm), p.n_ctx, p.llm.get("system_suffix", ""))
            self._summ_key = key
        self._idle_timer.stop()
        return self._summ

    def release_llm(self) -> None:
        if self._summ is not None and not self.worker:
            self._summ.unload()
            self._summ = None
            self._summ_key = None

    # ============================================================== Chatbot
    def _ask(self, question: str, history) -> None:
        if self.transcript is None:
            self.chat.on_aborted("Es gibt noch kein Transkript.")
            return
        if self.busy or self.recording:
            self.chat.on_aborted("Nicht möglich, solange eine Aufnahme oder Verarbeitung läuft.")
            return
        if not self.ensure_setup():
            self.chat.on_aborted("Die KI-Modelle sind noch nicht eingerichtet.")
            return
        text = self.transcript.text(True)
        w = AskWorker(self.get_summarizer(), text, question, history, self)
        w.token.connect(self.chat.on_token)
        w.answer_ready.connect(self.chat.on_answer)
        w.failed.connect(lambda m: (self.chat.on_aborted("Fehler"), self._on_failed(m)))
        w.status.connect(self._on_ask_status)
        w.cancelled.connect(lambda: self.chat.on_aborted())
        w.finished.connect(self._on_finished)
        self.worker, self.worker_kind = w, "ask"
        self.status_text = "Beantwortet eine Frage …"
        w.start()
        self.refresh_all()

    def _on_ask_status(self, text: str) -> None:
        if self.worker and not self.worker.cancel_event.is_set():
            self.status_text = text

    # ============================================================== Anhören
    def _on_player_changed(self) -> None:
        self.archive_view.update_play()
        self.work.update_play()

    # ============================================================== Aufnahme
    def _on_recording_starting(self) -> None:
        """Was Myna selbst abspielt, soll nicht in der neuen Aufnahme landen."""
        self.stop_sample()
        self.player_bar.unload()

    def _on_recording_started(self) -> None:
        self.refresh_all()

    def _on_recording_saved(self, path: str) -> None:
        if self.busy:   # sollte nicht vorkommen – dann nur Bescheid geben, nichts überschreiben
            self.toast(f"Aufnahme gespeichert: {Path(path).name} (Ordner Dokumente › Myna › Aufnahmen)")
            return
        self._reset_doc()
        self.file = path
        self.file_owned = True
        self.toast(f"Aufnahme gespeichert: {Path(path).name}")
        self.navigate("work")
        self.refresh_all()
        if self.settings.get("auto_after_recording", True) and not self.busy:
            self.run(True, True)

    # ============================================================ Sprecher
    def _names(self) -> list[str]:
        tr = self.transcript
        if not tr or not tr.has_speakers:
            return []
        n = self._num_speakers()
        return [tr.speaker_name(self.speaker_owner(i)) for i in range(n)]

    def _num_speakers(self) -> int:
        return self.transcript.num_speakers if self.transcript else 0

    def speaker_owner(self, idx: int | None) -> int | None:
        """Gleiche Namen werden zusammengeführt: Index des ersten Sprechers mit diesem Namen."""
        tr = self.transcript
        if idx is None or tr is None:
            return idx
        name = tr.speaker_names[idx].strip().lower() if idx < len(tr.speaker_names) else ""
        if not name:
            return idx
        for j, n in enumerate(tr.speaker_names):
            if n.strip().lower() == name:
                return j
        return idx

    def participants(self) -> list[str]:
        out: list[str] = []
        for n in self._names():
            if n not in out:
                out.append(n)
        return out

    def speaker_stats(self) -> list[dict]:
        tr = self.transcript
        n = self._num_speakers()
        dur = [0.0] * n
        cnt = [0] * n
        for s in tr.segments if tr else []:
            if s.speaker is not None:
                dur[s.speaker] += max(0.0, s.end - s.start)
                cnt[s.speaker] += 1
        total = sum(dur) or 1.0
        return [{"share": round(d / total * 100), "count": c} for d, c in zip(dur, cnt)]

    def _samples(self, i: int) -> list[dict]:
        if not self.entry or i >= len(self.entry.samples):
            return []
        return [s for s in self.entry.samples[i] if (self.entry.samples_dir / s["file"]).exists()]

    def sample_info(self, i: int) -> dict | None:
        lst = self._samples(i)
        if not lst or not self.transcript:
            return None
        k = self.sample_idx.get(i, 0) % len(lst)
        s = lst[k]
        segs = self.transcript.segments
        text = segs[s["segment"]].text if 0 <= s["segment"] < len(segs) else ""
        if len(text) > 140:
            cut = text.rfind(" ", 0, 140)
            text = text[:cut if cut > 0 else 140] + " …"
        return {"text": text, "time": fmt_time(s["start"]), "secs": max(1, round(s["end"] - s["start"])),
                "pos": k + 1, "total": len(lst)}

    def play_sample(self, i: int) -> None:
        if self.playing_speaker == i:
            self.stop_sample()
            return
        lst = self._samples(i)
        if not lst:
            return
        s = lst[self.sample_idx.get(i, 0) % len(lst)]
        path = str(self.entry.samples_dir / s["file"])
        self.player_bar.pause()
        self.playing_speaker = i
        self._play_path = path
        self.player.play(path, lambda err, p=path: self._play_done.emit(p, err))
        self.work.update_samples()

    def _on_play_done(self, path: str, err) -> None:
        if path != self._play_path:
            return
        self._play_path = None
        self.playing_speaker = None
        self.work.update_samples()
        if err:
            self.toast("⚠  " + err)

    def stop_sample(self) -> None:
        if self.playing_speaker is not None or self._play_path:
            self.player.stop()
            self._play_path = None
            self.playing_speaker = None
            if hasattr(self, "work"):
                self.work.update_samples()

    def next_sample(self, i: int) -> None:
        lst = self._samples(i)
        if not lst:
            return
        self.sample_idx[i] = (self.sample_idx.get(i, 0) + 1) % len(lst)
        if self.playing_speaker == i:
            self.playing_speaker = None
            self.play_sample(i)
        else:
            self.work.update_samples()

    def set_speaker_name(self, i: int, text: str) -> None:
        tr = self.transcript
        if not tr:
            return
        n = self._num_speakers()
        while len(tr.speaker_names) < n:
            tr.speaker_names.append("")
        tr.speaker_names[i] = text
        if i in tr.auto_names:
            tr.auto_names.remove(i)   # von Hand geändert: kein KI-Hinweis mehr
        self._save_timer.start()
        self.work.refresh(typing=True)

    def merge_speakers(self, i: int, into: int) -> None:
        """Die KI hat eine Person für zwei gehalten: Sprecher i geht in Sprecher into auf."""
        tr = self.transcript
        n = self._num_speakers()
        if not tr or self.busy or i == into or not (0 <= i < n and 0 <= into < n):
            return
        self.stop_sample()
        samples = [list(x) for x in self.entry.samples] if self.entry else []
        samples += [[] for _ in range(n - len(samples))]
        before = tr.to_dict()
        new = tr.merge_speakers(i, into)
        self.merges.append((before, samples, new, (i, into)))
        if self.entry:
            merged: list[list] = [[] for _ in range(n - 1)]
            for k in [into] + [k for k in range(n) if k != into]:    # die Proben von `into` zuerst
                merged[new[k]] += samples[k]
            self.entry.samples = merged
        self.sample_idx = {new[k]: v for k, v in self.sample_idx.items() if k not in (i, into)}
        self._speakers_changed()
        self.toast(f"Zusammengeführt als {tr.speaker_name(new[into])}")

    def undo_merge(self) -> None:
        """Letztes Zusammenführen zurücknehmen. Namen, die danach vergeben wurden, bleiben bei den anderen."""
        tr = self.transcript
        if not tr or self.busy or not self.merges:
            return
        self.stop_sample()
        before, samples, new, pair = self.merges.pop()
        old = Transcript.from_dict(before)
        names = old.speaker_names + [""] * (len(new) - len(old.speaker_names))
        auto = {k for k in old.auto_names if k in pair}
        for k in range(len(new)):
            if k not in pair:
                names[k] = tr.speaker_names[new[k]]
                if new[k] in tr.auto_names:
                    auto.add(k)
        tr.speaker_names, tr.auto_names = names, sorted(auto)
        for s, o in zip(tr.segments, old.segments):
            s.speaker = o.speaker
        if self.entry:
            self.entry.samples = samples
        self.sample_idx = {}
        self._speakers_changed()
        self.toast("Zusammenführen rückgängig gemacht")

    def _speakers_changed(self) -> None:
        self._save_timer.stop()
        self._save_entry()
        self.speaker_version += 1
        self.work.refresh()

    def set_panel(self, open_: bool) -> None:
        self.panel_open = open_
        if not open_:
            self.stop_sample()
        self.work.refresh()

    def set_seg(self, key: str) -> None:
        if key != "tr":
            self.stop_sample()
        self.seg = key
        self.work.refresh()

    def speaker_hint(self) -> str:
        if self.settings.get("speakers", "auto") != "off" and not models.speaker_installed():
            return ("Das Modell für die Sprechererkennung ist noch nicht installiert. "
                    "Du kannst es unter Einstellungen herunterladen (ca. 27 MB).")
        return ""

    def banner(self) -> tuple[str, str, str]:
        tr = self.transcript
        if self.busy or not tr or not tr.has_speakers:
            return "", "", ""
        if self.summary_md and self.entry and self.entry.summary_names and \
                self.entry.summary_names != self._names():
            return ("names", "Die Sprecher wurden geändert. Fasse neu zusammen, damit sie auch in der "
                             "Zusammenfassung stimmen.", "Neu zusammenfassen")
        auto = [tr.speaker_names[i] for i in tr.auto_names if i < len(tr.speaker_names)]
        if auto:
            n = self._num_speakers()
            left = n - len(auto)
            rest = (" Ein weiterer Sprecher hat noch keinen Namen." if left == 1 else
                    f" {left} weitere Sprecher haben noch keinen Namen." if left > 1 else "")
            return ("auto", f"Die KI hat Namen aus dem Gespräch erkannt: {', '.join(auto)}.{rest} "
                            "Stimmt etwas nicht, ändere es in den Sprecherkarten.", "Namen prüfen")
        if not any(n.strip() for n in tr.speaker_names):
            n = self._num_speakers()
            return ("speakers", f"Es {'wurde' if n == 1 else 'wurden'} {n} Sprecher erkannt. Vergib Namen, dann "
                                "stehen sie auch in der Zusammenfassung.", "Namen vergeben")
        return "", "", ""

    # ============================================================ Texte
    def doc_title(self) -> str:
        if self.entry:
            return self.entry.name
        if self.file:
            return Path(self.file).stem
        return "Neue Aufnahme"

    def doc_meta(self) -> str:
        if self.busy and self.worker_kind == "pipeline":
            return self.status_text
        if self.entry:
            e = self.entry
            parts = [f"{archive.rel_day(e.created_dt)}, {e.created_dt:%H:%M} Uhr"]
            if e.duration:
                parts.append(archive.fmt_duration(e.duration))
            if e.language:
                parts.append(LANG_NAMES.get(e.language, e.language))
            return " · ".join(parts)
        if self.file:
            return "Bereit zum Transkribieren"
        return "Datei wählen oder ein Meeting aufnehmen"

    def transcript_info(self) -> str:
        tr = self.transcript
        if not tr:
            return ""
        words = sum(len(s.text.split()) for s in tr.segments)
        parts = [f"{words:,} Wörter".replace(",", "."), archive.fmt_duration(tr.duration)]
        if tr.has_speakers:
            parts.append(f"{len(self.participants())} Sprecher")
        return " · ".join(parts)

    def source_path(self) -> str:
        return (self.entry.source if self.entry else self.file) or ""

    # ============================================================ Export
    def summary_edited(self) -> None:
        if self.busy:
            return
        self._summary_dirty = True
        QTimer.singleShot(0, self._flush_summary_later)

    def _flush_summary_later(self) -> None:
        if not hasattr(self, "_flush_timer"):
            self._flush_timer = QTimer(self, singleShot=True, interval=800)
            self._flush_timer.timeout.connect(self._flush_summary_edit)
        self._flush_timer.start()

    def _flush_summary_edit(self) -> None:
        if not self._summary_dirty or not hasattr(self, "work"):
            return
        self._summary_dirty = False
        md = self.work.sum_view.toMarkdown().strip()
        self.summary_md = md
        if self.entry:
            self.entry.summary_md = md
            self._save_entry()

    def _summary_text(self) -> str:
        self._flush_summary_edit()
        return self.summary_md

    def copy(self, what: str) -> None:
        if what == "transcript":
            text = self.transcript.text(bool(self.settings.get("timestamps", True))) if self.transcript else ""
        else:
            text = self._summary_text()
        if not text.strip():
            return
        QGuiApplication.clipboard().setText(text)
        self.toast("In die Zwischenablage kopiert")

    def save(self, kind: str, ext: str) -> None:
        if kind == "transcript":
            if not self.transcript:
                return
            content = self.transcript.text(bool(self.settings.get("timestamps", True)))
            if ext != ".txt" and "\n\n" not in content:
                content = content.replace("\n", "\n\n")  # Zeilen als Absätze behalten
            label = "Transkript"
        else:
            content = self._summary_text()
            label = self.summary_label or "Zusammenfassung"
            if label == "Eigene Anweisung":
                label = "Ergebnis"
        if not content.strip():
            return
        stem = self.doc_title()
        safe = templates.safe_filename(f"{stem} – {label}")
        start_dir = Path(self.settings.get("export_dir") or config.user_folder())
        names = {".docx": "Word-Dokument (*.docx)", ".pdf": "PDF (*.pdf)", ".md": "Markdown (*.md)",
                 ".txt": "Text (*.txt)"}
        path, _ = QFileDialog.getSaveFileName(self, f"{label} speichern", str(start_dir / (safe + ext)), names[ext])
        if not path:
            return
        if Path(path).suffix.lower() != ext:
            path += ext
        try:
            exporter.export(content, path, f"{label}: {stem}")
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, config.APP_NAME, f"Speichern fehlgeschlagen:\n{e}")
            return
        self.settings["export_dir"] = str(Path(path).parent)
        config.save_settings(self.settings)
        self.toast(f"Gespeichert: {Path(path).name}")

    def reveal_source(self) -> None:
        src = self.source_path()
        if not src or not Path(src).exists():
            self.toast("⚠  Die Originaldatei wurde nicht gefunden.")
            return
        try:
            if sys.platform == "win32":
                subprocess.Popen(["explorer", "/select,", str(Path(src))])
                return
            if sys.platform == "darwin":
                subprocess.Popen(["open", "-R", src])
                return
        except OSError:
            pass
        self.open_folder(Path(src).parent)

    # ============================================================ Beenden
    def closeEvent(self, e) -> None:  # noqa: N802
        if self.recording:
            # Startet die Aufnahme erst oder wird sie schon gespeichert, gibt es nichts zu entscheiden
            if self.record.recording:
                q = "Es läuft noch eine Aufnahme. Aufnahme speichern und beenden?"
                if QMessageBox.question(self, config.APP_NAME, q) != QMessageBox.Yes:
                    e.ignore()
                    return
            self.record.shutdown()
        if self.worker:
            if QMessageBox.question(self, config.APP_NAME,
                                    "Es läuft noch eine Verarbeitung. Wirklich beenden?") != QMessageBox.Yes:
                e.ignore()
                return
            self.worker.cancel()
            self.setWindowTitle(f"{config.APP_NAME} – wird beendet …")
            QGuiApplication.setOverrideCursor(Qt.WaitCursor)
            stopped = self.worker.wait(30000)
            QGuiApplication.restoreOverrideCursor()
        else:
            stopped = True
        self.player.stop()
        self._flush_summary_edit()
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._save_entry()
        config.save_settings(self.settings)
        super().closeEvent(e)
        if not stopped:
            # Die KI-Bibliothek reagiert nicht auf den Abbruch: Alles ist gespeichert, also hart beenden,
            # statt beim Aufräumen des noch laufenden Threads abzustürzen.
            os._exit(0)
