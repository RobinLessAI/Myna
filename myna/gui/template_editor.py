"""Einfacher Editor zum Anlegen und Bearbeiten von Vorlagen."""
from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
                               QPushButton, QSplitter, QVBoxLayout, QWidget)

from .. import config, templates
from ..templates import Template

HELP = ("Beschreibe in normaler Sprache, wie die Zusammenfassung aussehen soll. "
        "Am besten mit Überschriften (## Überschrift) und kurzen Anweisungen darunter. "
        "Das Sprachmodell hält sich an diese Gliederung.")

NEW_BODY = """Fasse das Transkript mit dieser Gliederung zusammen:

## Überblick
Zwei bis drei Sätze zum Inhalt.

## Wichtigste Punkte
Stichpunkte mit den wichtigsten Inhalten.
"""


class TemplateEditor(QDialog):
    def __init__(self, select_name: str | None = None, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Vorlagen bearbeiten")
        self.resize(900, 600)
        self.current: Template | None = None
        self.dirty = False

        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._on_select)
        new_btn = QPushButton("Neue Vorlage")
        new_btn.clicked.connect(lambda: self._new())
        dup_btn = QPushButton("Kopieren")
        dup_btn.clicked.connect(self._duplicate)
        del_btn = QPushButton("Löschen")
        del_btn.clicked.connect(self._delete)
        folder_btn = QPushButton("Vorlagen-Ordner öffnen")
        folder_btn.clicked.connect(lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(str(config.templates_dir()))))

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        ll.addWidget(self.list)
        row = QHBoxLayout()
        row.addWidget(new_btn)
        row.addWidget(dup_btn)
        row.addWidget(del_btn)
        ll.addLayout(row)
        ll.addWidget(folder_btn)

        self.name = QLineEdit()
        self.desc = QLineEdit()
        self.body = QPlainTextEdit()
        for w in (self.name, self.desc):
            w.textEdited.connect(self._mark_dirty)
        self.body.textChanged.connect(self._mark_dirty)
        help_lbl = QLabel(HELP)
        help_lbl.setWordWrap(True)
        help_lbl.setStyleSheet("color:#555")
        self.save_btn = QPushButton("Speichern")
        self.save_btn.setObjectName("Primary")
        self.save_btn.clicked.connect(self._save)

        right = QWidget()
        form = QFormLayout()
        form.addRow("Name:", self.name)
        form.addRow("Beschreibung:", self.desc)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addLayout(form)
        rl.addWidget(help_lbl)
        rl.addWidget(self.body, 1)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        close_btn = QPushButton("Schließen")
        close_btn.clicked.connect(self.close)
        bottom.addWidget(close_btn)
        bottom.addWidget(self.save_btn)
        rl.addLayout(bottom)

        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([260, 640])
        QVBoxLayout(self).addWidget(split)
        self._reload(select_name)

    # ------------------------------------------------------------------
    def _reload(self, select_name: str | None = None) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        for t in templates.load_all():
            item = QListWidgetItem(t.name)
            item.setData(256, t)
            self.list.addItem(item)
        self.list.blockSignals(False)
        idx = 0
        for i in range(self.list.count()):
            if self.list.item(i).text() == select_name:
                idx = i
        if self.list.count():
            self.list.setCurrentRow(idx)
            self._on_select(self.list.currentItem(), None)

    def _mark_dirty(self, *_):
        self.dirty = True

    def _maybe_save(self) -> bool:
        if not self.dirty or self.current is None:
            return True
        r = QMessageBox.question(self, "Änderungen speichern?",
                                 f"Änderungen an „{self.current.name}“ speichern?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Save:
            self._save()
        return True

    def _on_select(self, item, _prev) -> None:
        if item is None:
            return
        t: Template = item.data(256)
        self.current = t
        self.name.setText(t.name)
        self.desc.setText(t.description)
        self.body.blockSignals(True)
        self.body.setPlainText(t.body)
        self.body.blockSignals(False)
        self.dirty = False

    def _save(self) -> None:
        if self.current is None:
            return
        name = self.name.text().strip() or "Neue Vorlage"
        self.current.name = name
        self.current.description = self.desc.text().strip()
        self.current.body = self.body.toPlainText()
        templates.save(self.current)
        self.dirty = False
        self._reload(name)

    def _new(self, body: str = NEW_BODY, name: str = "Neue Vorlage") -> None:
        if not self._maybe_save():
            return
        existing = {self.list.item(i).text() for i in range(self.list.count())}
        base, n = name, 2
        while name in existing or (config.templates_dir() / f"{templates.safe_filename(name)}.md").exists():
            name = f"{base} {n}"
            n += 1
        t = Template(name=name, description="", body=body)
        templates.save(t)
        self.dirty = False
        self._reload(name)
        self.name.setFocus()
        self.name.selectAll()

    def _duplicate(self) -> None:
        if self.current:
            self._new(self.body.toPlainText(), f"{self.current.name} (Kopie)")

    def _delete(self) -> None:
        if self.current is None:
            return
        if QMessageBox.question(self, "Vorlage löschen",
                                f"Vorlage „{self.current.name}“ wirklich löschen?") != QMessageBox.Yes:
            return
        templates.delete(self.current)
        self.current = None
        self.dirty = False
        self._reload()

    def closeEvent(self, e) -> None:  # noqa: N802
        if self._maybe_save():
            super().closeEvent(e)
        else:
            e.ignore()
