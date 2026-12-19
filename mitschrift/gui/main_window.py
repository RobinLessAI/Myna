"""Hauptfenster."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QAction, QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout,
                               QInputDialog, QLabel, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar,
                               QPushButton, QTabWidget, QTextEdit, QVBoxLayout, QWidget)

from .. import config, exporter, models, templates
from ..templates import Template
from ..transcriber import Transcript
from .chat_tab import ChatTab
from .record_panel import RecordPanel
from .setup_dialog import SetupDialog
from .template_editor import TemplateEditor
from .workers import AskWorker, PipelineWorker

CUSTOM = "__eigene_anweisung__"
LLM_IDLE_MS = 10 * 60 * 1000  # Sprachmodell nach 10 Min. ohne Nutzung aus dem Speicher nehmen

MEDIA_EXT = ("mp3", "wav", "m4a", "mp4", "mov", "mkv", "webm", "ogg", "opus", "flac",
             "aac", "wma", "aiff", "aif", "m4v", "avi", "3gp", "amr")
MEDIA_FILTER = "Audio/Video (" + " ".join(f"*.{e}" for e in MEDIA_EXT) + ");;Alle Dateien (*)"

LANGUAGES = [("Deutsch", "de"), ("Automatisch erkennen", "auto"), ("Englisch", "en"),
             ("Französisch", "fr"), ("Spanisch", "es"), ("Italienisch", "it"),
             ("Niederländisch", "nl"), ("Polnisch", "pl"), ("Portugiesisch", "pt"),
             ("Türkisch", "tr"), ("Russisch", "ru"), ("Ukrainisch", "uk"), ("Arabisch", "ar")]


class DropZone(QFrame):
    """Fläche zum Hineinziehen oder Anklicken einer Datei."""

    def __init__(self, on_file, parent=None):
        super().__init__(parent)
        self.on_file = on_file
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setObjectName("dropzone")
        self.label = QLabel()
        self.label.setAlignment(Qt.AlignCenter)
        self.label.setWordWrap(True)
        QVBoxLayout(self).addWidget(self.label)
        self.set_file(None)
        self._style(False)

    def _style(self, hover: bool) -> None:
        color = "#3b82f6" if hover else "#9aa5b1"
        bg = "#eef4ff" if hover else "#fafbfc"
        self.setStyleSheet(f"#dropzone {{ border: 2px dashed {color}; border-radius: 10px; "
                           f"background: {bg}; min-height: 70px; }} QLabel {{ color:#333; }}")

    def set_file(self, path: str | None) -> None:
        if path:
            self.label.setText(f"<b>{Path(path).name}</b><br>"
                               f"<span style='color:#666'>Klicken, um eine andere Datei zu wählen</span>")
        else:
            self.label.setText("<b>Audio- oder Videodatei hierher ziehen</b><br>"
                               "<span style='color:#666'>oder klicken, um eine Datei auszuwählen "
                               "(MP3, WAV, M4A, MP4 …)</span>")

    def mousePressEvent(self, _e):  # noqa: N802
        self.on_file(None)

    def dragEnterEvent(self, e):  # noqa: N802
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self._style(True)

    def dragLeaveEvent(self, _e):  # noqa: N802
        self._style(False)

    def dropEvent(self, e):  # noqa: N802
        self._style(False)
        urls = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if urls:
            self.on_file(urls[0])


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = config.load_settings()
        self.audio_path: str | None = None
        self.transcript: Transcript | None = None
        self.summary_md = ""
        self.worker: PipelineWorker | AskWorker | None = None
        self._summ = None          # geladenes Sprachmodell (wird zwischen Aufgaben weiterverwendet)
        self._summ_key = None
        self._idle_timer = QTimer(self, singleShot=True, interval=LLM_IDLE_MS)
        self._idle_timer.timeout.connect(self.release_llm)
        self._render_timer = QTimer(self, singleShot=True, interval=150)
        self._render_timer.timeout.connect(self._render_summary)

        self.setWindowTitle(config.APP_NAME)
        self.resize(1000, 760)
        self._build_menu()
        self._build_ui()
        self._load_templates(self.settings.get("template"))
        self._update_profile_label()
        self._set_busy(False)

    # ------------------------------------------------------------------ UI
    def _build_menu(self) -> None:
        mb = self.menuBar()
        m = mb.addMenu("&Datei")
        self._act(m, "Audio-/Videodatei öffnen …", lambda: self._choose_file(None), "Ctrl+O")
        self._act(m, "Transkript (Textdatei) laden …", self._load_transcript_file)
        m.addSeparator()
        self._act(m, "Transkript speichern …", lambda: self._export("transcript"), "Ctrl+S")
        self._act(m, "Zusammenfassung speichern …", lambda: self._export("summary"), "Ctrl+Shift+S")
        m.addSeparator()
        self._act(m, "Beenden", self.close, "Ctrl+Q")

        m = mb.addMenu("&Vorlagen")
        self._act(m, "Vorlagen bearbeiten …", self._edit_templates)
        self._act(m, "Vorlagen-Ordner öffnen", lambda: self._open_folder(config.templates_dir()))
        self._act(m, "Mitgelieferte Vorlagen wiederherstellen", self._restore_templates)

        m = mb.addMenu("&Einstellungen")
        self._act(m, "Leistungsprofil ändern …", self._change_profile)
        self._act(m, "Modell-Ordner öffnen", lambda: self._open_folder(config.models_dir()))

        m = mb.addMenu("&Hilfe")
        self._act(m, f"Über {config.APP_NAME}", self._about)

    def _act(self, menu, text, slot, shortcut=None) -> QAction:
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(shortcut)
        a.triggered.connect(slot)
        menu.addAction(a)
        return a

    def _build_ui(self) -> None:
        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(16, 12, 16, 12)

        top = QHBoxLayout()
        self.drop = DropZone(self._choose_file)
        top.addWidget(self.drop, 3)
        self.rec_panel = RecordPanel(self.settings)
        self.rec_panel.started.connect(lambda: self._set_busy(bool(self.worker)))
        self.rec_panel.finished.connect(self._on_recording_saved)
        top.addWidget(self.rec_panel, 2)
        lay.addLayout(top)

        opts = QHBoxLayout()
        opts.addWidget(QLabel("Sprache der Aufnahme:"))
        self.lang = QComboBox()
        for label, code in LANGUAGES:
            self.lang.addItem(label, code)
        i = self.lang.findData(self.settings.get("language", "de"))
        self.lang.setCurrentIndex(max(0, i))
        opts.addWidget(self.lang)
        opts.addSpacing(16)
        opts.addWidget(QLabel("Vorlage:"))
        self.template_box = QComboBox()
        self.template_box.setMinimumWidth(220)
        opts.addWidget(self.template_box, 1)
        edit_btn = QPushButton("Bearbeiten …")
        edit_btn.clicked.connect(self._edit_templates)
        opts.addWidget(edit_btn)
        lay.addLayout(opts)

        self.template_desc = QLabel()
        self.template_desc.setStyleSheet("color:#666")
        self.template_box.currentIndexChanged.connect(self._on_template_changed)
        lay.addWidget(self.template_desc)

        # Freier Prompt ("Eigene Anweisung")
        self.custom_panel = QFrame()
        cl = QVBoxLayout(self.custom_panel)
        cl.setContentsMargins(0, 0, 0, 0)
        self.custom_edit = QPlainTextEdit()
        self.custom_edit.setPlaceholderText(
            "Schreibe hier, was das Sprachmodell mit dem Transkript machen soll, z. B.:\n"
            "„Schreibe aus dem Gespräch einen LinkedIn-Beitrag mit höchstens 150 Wörtern.“\n"
            "„Liste alle Einwände des Kunden auf und formuliere zu jedem eine Antwort.“")
        self.custom_edit.setPlainText(self.settings.get("custom_prompt", ""))
        self.custom_edit.setFixedHeight(90)
        cl.addWidget(self.custom_edit)
        crow = QHBoxLayout()
        chint = QLabel("Die Anweisung gilt für „Transkribieren und zusammenfassen“ und „Neu zusammenfassen“.")
        chint.setStyleSheet("color:#666")
        crow.addWidget(chint, 1)
        save_tpl = QPushButton("Als Vorlage speichern …")
        save_tpl.clicked.connect(self._save_custom_as_template)
        crow.addWidget(save_tpl)
        cl.addLayout(crow)
        self.custom_panel.hide()
        lay.addWidget(self.custom_panel)

        actions = QHBoxLayout()
        self.start_btn = QPushButton("▶  Transkribieren und zusammenfassen")
        self.start_btn.setStyleSheet("QPushButton { background:#2563eb; color:white; padding:8px 16px;"
                                     " border-radius:6px; font-weight:bold; }"
                                     "QPushButton:disabled { background:#9db5ec; }")
        self.start_btn.clicked.connect(lambda: self._run(transcribe=True, summarize=True))
        self.only_tr_btn = QPushButton("Nur transkribieren")
        self.only_tr_btn.clicked.connect(lambda: self._run(transcribe=True, summarize=False))
        self.resum_btn = QPushButton("Neu zusammenfassen")
        self.resum_btn.setToolTip("Das vorhandene Transkript mit der gewählten Vorlage erneut zusammenfassen")
        self.resum_btn.clicked.connect(lambda: self._run(transcribe=False, summarize=True))
        self.cancel_btn = QPushButton("Abbrechen")
        self.cancel_btn.clicked.connect(self._cancel)
        for b in (self.start_btn, self.only_tr_btn, self.resum_btn):
            actions.addWidget(b)
        actions.addStretch(1)
        actions.addWidget(self.cancel_btn)
        lay.addLayout(actions)

        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(8)
        self.status = QLabel("Bereit.")
        lay.addWidget(self.bar)
        lay.addWidget(self.status)

        self.tabs = QTabWidget()
        # Transkript
        tr_page = QWidget()
        tl = QVBoxLayout(tr_page)
        self.tr_edit = QPlainTextEdit()
        self.tr_edit.setPlaceholderText("Hier erscheint das Transkript. Du kannst es vor dem "
                                        "Zusammenfassen korrigieren.")
        tl.addWidget(self.tr_edit, 1)
        row = QHBoxLayout()
        self.ts_check = QCheckBox("Zeitstempel anzeigen")
        self.ts_check.setChecked(bool(self.settings.get("timestamps", True)))
        self.ts_check.toggled.connect(self._toggle_timestamps)
        row.addWidget(self.ts_check)
        row.addStretch(1)
        row.addWidget(self._btn("Kopieren", lambda: self._copy(self.tr_edit.toPlainText())))
        row.addWidget(self._btn("Speichern …", lambda: self._export("transcript")))
        tl.addLayout(row)
        self.tabs.addTab(tr_page, "Transkript")
        # Zusammenfassung
        su_page = QWidget()
        sl = QVBoxLayout(su_page)
        self.su_edit = QTextEdit()
        self.su_edit.setPlaceholderText("Hier erscheint die Zusammenfassung.")
        self.su_edit.document().setDefaultStyleSheet("table { border-collapse: collapse; } "
                                                     "td, th { border: 1px solid #ccc; padding: 4px; }")
        sl.addWidget(self.su_edit, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self._btn("Kopieren", lambda: self._copy(self._summary_markdown())))
        row.addWidget(self._btn("Speichern …", lambda: self._export("summary")))
        sl.addLayout(row)
        self.tabs.addTab(su_page, "Zusammenfassung")
        # Fragen an das Transkript
        self.chat = ChatTab()
        self.chat.ask.connect(self._ask)
        self.tabs.addTab(self.chat, "Fragen")
        lay.addWidget(self.tabs, 1)

        self.profile_label = QLabel()
        self.profile_label.setStyleSheet("color:#666")
        self.statusBar().addPermanentWidget(self.profile_label)
        self.statusBar().showMessage("🔒 Offline – alle Daten bleiben auf diesem Computer")
        self.setCentralWidget(central)

    def _btn(self, text, slot) -> QPushButton:
        b = QPushButton(text)
        b.clicked.connect(slot)
        return b

    # ------------------------------------------------------------- Vorlagen
    def _load_templates(self, select: str | None = None) -> None:
        self.template_box.blockSignals(True)
        self.template_box.clear()
        for t in templates.load_all():
            self.template_box.addItem(t.name, t)
        self.template_box.insertSeparator(self.template_box.count())
        self.template_box.addItem("✏️ Eigene Anweisung (freier Prompt) …", CUSTOM)
        self.template_box.blockSignals(False)
        i = self.template_box.findText(select) if select else -1
        self.template_box.setCurrentIndex(max(0, i))
        self._on_template_changed()

    def _on_template_changed(self, *_):
        t = self.template_box.currentData()
        custom = t == CUSTOM
        self.custom_panel.setVisible(custom)
        self.template_desc.setVisible(not custom)
        self.template_desc.setText(t.description if isinstance(t, Template) else "")
        if custom:
            self.custom_edit.setFocus()

    def _current_template(self) -> Template | None:
        t = self.template_box.currentData()
        if t == CUSTOM:
            text = self.custom_edit.toPlainText().strip()
            return Template("Eigene Anweisung", "", text) if text else None
        return t if isinstance(t, Template) else None

    def _template_label(self) -> str:
        return "Ergebnis" if self.template_box.currentData() == CUSTOM else self.template_box.currentText()

    def _save_custom_as_template(self) -> None:
        text = self.custom_edit.toPlainText().strip()
        if not text:
            QMessageBox.information(self, config.APP_NAME, "Bitte zuerst eine Anweisung eingeben.")
            return
        name, ok = QInputDialog.getText(self, "Als Vorlage speichern", "Name der Vorlage:")
        name = name.strip()
        if not ok or not name:
            return
        existing = {t.name for t in templates.load_all()}
        if name in existing and QMessageBox.question(
                self, "Vorlage ersetzen?", f"Eine Vorlage „{name}“ gibt es schon. Ersetzen?") != QMessageBox.Yes:
            return
        old = next((t for t in templates.load_all() if t.name == name), None)
        templates.save(Template(name, "Eigene Anweisung", text, old.path if old else None))
        self._load_templates(name)
        self.statusBar().showMessage(f"Vorlage „{name}“ gespeichert.", 4000)

    def _edit_templates(self) -> None:
        current = self.template_box.currentText()
        TemplateEditor(current, self).exec()
        self._load_templates(current)

    def _restore_templates(self) -> None:
        if QMessageBox.question(self, "Vorlagen wiederherstellen",
                                "Die mitgelieferten Vorlagen werden in den Originalzustand "
                                "zurückgesetzt. Eigene Vorlagen bleiben erhalten. Fortfahren?") == QMessageBox.Yes:
            templates.install_defaults(force=True)
            self._load_templates(self.template_box.currentText())

    # -------------------------------------------------------------- Dateien
    def _choose_file(self, path: str | None) -> None:
        if path is None:
            path, _ = QFileDialog.getOpenFileName(self, "Audio- oder Videodatei wählen",
                                                  self.settings.get("last_dir", ""), MEDIA_FILTER)
            if not path:
                return
        self.audio_path = path
        self.settings["last_dir"] = str(Path(path).parent)
        self.drop.set_file(path)
        self.status.setText("Datei gewählt. Klicke auf „Transkribieren und zusammenfassen“.")

    def _load_transcript_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Transkript laden", self.settings.get("last_dir", ""),
                                              "Textdateien (*.txt *.md);;Alle Dateien (*)")
        if path:
            self.transcript = None
            self.tr_edit.setPlainText(Path(path).read_text(encoding="utf-8", errors="replace"))
            self.chat.clear()
            self.tabs.setCurrentIndex(0)
            self.status.setText("Transkript geladen. Wähle eine Vorlage und klicke auf „Neu zusammenfassen“.")

    def _open_folder(self, path: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))

    # -------------------------------------------------------------- Profil
    def current_profile(self) -> models.Profile | None:
        key = self.settings.get("profile")
        if not key:
            return None
        try:
            return models.get_profile(key)
        except KeyError:
            return None

    def _update_profile_label(self) -> None:
        p = self.current_profile()
        self.profile_label.setText(f"Profil: {p.label.split(' –')[0]}" if p else "Nicht eingerichtet")

    def ensure_setup(self) -> bool:
        p = self.current_profile()
        if p and models.profile_installed(p):
            return True
        return self._change_profile()

    def _change_profile(self) -> bool:
        if self.worker:
            return False
        self.release_llm()
        dlg = SetupDialog(self.settings.get("profile"), self)
        if dlg.exec() and dlg.selected_profile:
            self.settings["profile"] = dlg.selected_profile
            config.save_settings(self.settings)
            self._update_profile_label()
            return True
        return False

    # ---------------------------------------------------------------- Lauf
    def _run(self, transcribe: bool, summarize: bool) -> None:
        if self.worker:
            return
        if transcribe and not self.audio_path:
            self._choose_file(None)
            if not self.audio_path:
                return
        if not transcribe and not self.tr_edit.toPlainText().strip():
            QMessageBox.information(self, config.APP_NAME,
                                    "Es gibt noch kein Transkript. Bitte zuerst eine Datei transkribieren "
                                    "oder über „Datei → Transkript laden“ einen Text öffnen.")
            return
        if not self.ensure_setup():
            return
        profile = self.current_profile()
        template = self._current_template() if summarize else None
        if summarize and template is None:
            msg = ("Bitte zuerst eine eigene Anweisung eingeben." if self.template_box.currentData() == CUSTOM
                   else "Bitte zuerst eine Vorlage anlegen.")
            QMessageBox.warning(self, config.APP_NAME, msg)
            return

        self.settings.update(language=self.lang.currentData(), template=self.template_box.currentText(),
                             timestamps=self.ts_check.isChecked())
        config.save_settings(self.settings)

        if transcribe:
            self.release_llm()  # Arbeitsspeicher für die Transkription freimachen
            self.transcript = None
            self.tr_edit.clear()
            self.chat.clear()
            self.tabs.setCurrentIndex(0)
        if summarize:
            self.summary_md = ""
            self.su_edit.clear()

        self.worker = PipelineWorker(
            profile,
            audio_path=self.audio_path if transcribe else None,
            transcript_text=None if transcribe else self.tr_edit.toPlainText(),
            template=template, language=self.lang.currentData(),
            timestamps=self.ts_check.isChecked(),
            summarizer=self.get_summarizer() if summarize else None, parent=self)
        w = self.worker
        w.status.connect(self.status.setText)
        w.progress.connect(lambda p: self.bar.setValue(int(p * 1000)))
        w.segment.connect(self._on_segment)
        w.transcript_ready.connect(self._on_transcript)
        w.summary_token.connect(self._on_token)
        w.summary_ready.connect(self._on_summary)
        w.failed.connect(self._on_failed)
        w.cancelled.connect(lambda: self.status.setText("Abgebrochen."))
        w.finished.connect(self._on_finished)
        self._set_busy(True)
        w.start()

    def _on_segment(self, text: str) -> None:
        if self.transcript is None:
            self.tr_edit.appendPlainText(text)

    def _on_transcript(self, tr: Transcript) -> None:
        self.transcript = tr
        self.tr_edit.setPlainText(tr.text(self.ts_check.isChecked()))

    def _toggle_timestamps(self, on: bool) -> None:
        if self.transcript and not self.worker:
            self.tr_edit.setPlainText(self.transcript.text(on))

    def _on_token(self, tok: str) -> None:
        if not self.summary_md:
            self.tabs.setCurrentIndex(1)
        self.summary_md += tok
        if not self._render_timer.isActive():
            self._render_timer.start()

    def _render_summary(self) -> None:
        self.su_edit.setMarkdown(exporter.qt_markdown(self.summary_md))
        self.su_edit.document().setModified(False)
        sb = self.su_edit.verticalScrollBar()
        sb.setValue(sb.maximum())

    def _on_summary(self, md: str) -> None:
        self._render_timer.stop()
        self.summary_md = md
        self.su_edit.setMarkdown(exporter.qt_markdown(md))
        self.su_edit.document().setModified(False)
        self.tabs.setCurrentIndex(1)

    def _on_failed(self, msg: str) -> None:
        self.status.setText("Fehler.")
        QMessageBox.critical(self, config.APP_NAME, msg)

    def _on_finished(self) -> None:
        self.worker = None
        self._set_busy(False)
        if self._summ is not None:
            self._idle_timer.start()

    def _cancel(self) -> None:
        if self.worker:
            self.status.setText("Wird abgebrochen …")
            self.worker.cancel()

    def _set_busy(self, busy: bool) -> None:
        recording = self.rec_panel.recording
        for b in (self.start_btn, self.only_tr_btn, self.resum_btn, self.drop,
                  self.lang, self.template_box):
            b.setEnabled(not busy and not recording)
        self.rec_panel.btn.setEnabled(recording or not busy)
        self.chat.set_busy(busy or recording)
        self.cancel_btn.setEnabled(busy)
        if not busy and self.bar.value() < 1000:
            self.bar.setValue(0)

    # ------------------------------------------------------- Sprachmodell
    def get_summarizer(self):
        """Gibt das (wiederverwendete) Sprachmodell für das aktuelle Profil zurück.

        Das Laden selbst passiert erst im Hintergrund-Thread bei der ersten Nutzung.
        """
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

    # ------------------------------------------------------------ Aufnahme
    def _on_recording_saved(self, path: str) -> None:
        self._choose_file(path)
        self.status.setText(f"Aufnahme gespeichert: {Path(path).name}")
        self._set_busy(bool(self.worker))
        if self.rec_panel.auto.isChecked() and not self.worker:
            self._run(transcribe=True, summarize=True)

    # -------------------------------------------------------------- Fragen
    def _ask(self, question: str, history) -> None:
        text = self.tr_edit.toPlainText().strip()
        if not text:
            self.chat.on_aborted("Es gibt noch kein Transkript. Bitte zuerst eine Datei transkribieren.")
            return
        if self.worker or not self.ensure_setup():
            self.chat.on_aborted("Nicht möglich, solange eine andere Verarbeitung läuft.")
            return
        self.worker = AskWorker(self.get_summarizer(), text, question, history, self)
        w = self.worker
        w.status.connect(self.status.setText)
        w.token.connect(self.chat.on_token)
        w.answer_ready.connect(self.chat.on_answer)
        w.failed.connect(lambda m: (self.chat.on_aborted("Fehler"), self._on_failed(m)))
        w.cancelled.connect(lambda: (self.chat.on_aborted(), self.status.setText("Abgebrochen.")))
        w.finished.connect(self._on_finished)
        self.bar.setRange(0, 0)  # unbestimmter Fortschritt
        w.finished.connect(lambda: self.bar.setRange(0, 1000))
        self._set_busy(True)
        w.start()

    # -------------------------------------------------------------- Export
    def _summary_markdown(self) -> str:
        if self.su_edit.document().isModified():
            return self.su_edit.toMarkdown()
        return self.summary_md

    def _copy(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self.statusBar().showMessage("In die Zwischenablage kopiert.", 3000)

    def _export(self, what: str) -> None:
        if what == "transcript":
            content, label = self.tr_edit.toPlainText(), "Transkript"
        else:
            content, label = self._summary_markdown(), self._template_label() or "Zusammenfassung"
        if not content.strip():
            QMessageBox.information(self, config.APP_NAME, f"Es gibt noch nichts zu speichern.")
            return
        stem = Path(self.audio_path).stem if self.audio_path else label
        default_name = f"{stem} – {label}.docx"
        start = str(Path(self.settings.get("last_dir") or Path.home()) / default_name)
        path, chosen = QFileDialog.getSaveFileName(self, f"{label} speichern", start, ";;".join(exporter.FORMATS))
        if not path:
            return
        ext = exporter.FORMATS.get(chosen, ".docx")
        if Path(path).suffix.lower() not in exporter.FORMATS.values():
            path += ext
        title = f"{label}: {stem}" if self.audio_path else label
        if what == "transcript":
            # Transkript ist reiner Text – Zeilen für Markdown/Word als Absätze behalten
            content = content.replace("\n", "\n\n") if "\n\n" not in content else content
        try:
            exporter.export(content, path, title)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(self, config.APP_NAME, f"Speichern fehlgeschlagen:\n{e}")
            return
        self.statusBar().showMessage(f"Gespeichert: {path}", 5000)

    # --------------------------------------------------------------- Sonst
    def _about(self) -> None:
        QMessageBox.about(
            self, f"Über {config.APP_NAME}",
            f"<h3>{config.APP_NAME} {config.APP_VERSION}</h3>"
            "<p>Transkription und Zusammenfassung nach Vorlagen – vollständig offline.</p>"
            "<p>Verwendet Open-Source-Software: faster-whisper / Whisper (MIT), llama.cpp (MIT), "
            "Qwen-Sprachmodelle (Apache 2.0), Qt for Python (LGPL).</p>"
            f"<p>Vorlagen: {config.templates_dir()}<br>Modelle: {config.models_dir()}</p>")

    def closeEvent(self, e) -> None:  # noqa: N802
        if self.rec_panel.recording:
            if QMessageBox.question(self, config.APP_NAME,
                                    "Es läuft noch eine Aufnahme. Aufnahme speichern und beenden?") != QMessageBox.Yes:
                e.ignore()
                return
            self.rec_panel.shutdown()
        if self.worker:
            if QMessageBox.question(self, config.APP_NAME,
                                    "Es läuft noch eine Verarbeitung. Wirklich beenden?") != QMessageBox.Yes:
                e.ignore()
                return
            self.worker.cancel()
            self.worker.wait(10000)
        self.settings.update(language=self.lang.currentData(), template=self.template_box.currentText(),
                             timestamps=self.ts_check.isChecked(),
                             custom_prompt=self.custom_edit.toPlainText(),
                             auto_after_recording=self.rec_panel.auto.isChecked(),
                             echo_cancel=self.rec_panel.echo.isChecked())
        config.save_settings(self.settings)
        super().closeEvent(e)
