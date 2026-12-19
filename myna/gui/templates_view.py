"""Vorlagen: Übersicht als Karten, Bearbeiten im Vorlagen-Editor."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QSizePolicy,
                               QScrollArea, QVBoxLayout, QWidget)

from .. import config, templates
from . import icons, theme
from .template_editor import TemplateEditor
from .widgets import button, clear_layout, esc, label

if TYPE_CHECKING:
    from .main_window import MainWindow


class TemplatesView(QWidget):
    def __init__(self, ctrl: "MainWindow"):
        super().__init__()
        self.ctrl = ctrl
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        head = QFrame()
        head.setObjectName("Header")
        hl = QHBoxLayout(head)
        hl.setContentsMargins(24, 14, 24, 14)
        tl = QVBoxLayout()
        tl.setSpacing(2)
        tl.addWidget(label("Vorlagen", "H1"))
        tl.addWidget(label("Vorlagen legen fest, wie eine Zusammenfassung aufgebaut ist. Gespeichert in "
                           "Dokumente › Myna › Vorlagen", "Small"))
        hl.addLayout(tl, 1)
        hl.addWidget(button("Ordner öffnen", icon="folder", slot=lambda: ctrl.open_folder(config.templates_dir())))
        hl.addWidget(button("Mitgelieferte wiederherstellen", slot=self._restore))
        root.addWidget(head)

        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        inner.setObjectName("Content")
        sa.setObjectName("Content")
        ol = QVBoxLayout(inner)
        ol.setContentsMargins(24, 20, 24, 20)
        self.grid = QGridLayout()
        self.grid.setSpacing(14)
        ol.addLayout(self.grid)
        ol.addStretch(1)
        sa.setWidget(inner)
        root.addWidget(sa, 1)

    def refresh(self) -> None:
        clear_layout(self.grid)
        cols = 3
        items = templates.load_all()
        for i, t in enumerate(items):
            b = QPushButton()
            b.setObjectName("Card")
            b.setCursor(Qt.PointingHandCursor)
            b.setMinimumHeight(140)
            b.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)  # Höhe richtet sich nach dem Inhalt
            b.setAccessibleName(f"Vorlage {t.name} bearbeiten")
            b.setStyleSheet(f"QPushButton#Card {{ text-align:left; background:#fff; border:1px solid {theme.BORDER_SOFT};"
                            f" border-radius:14px; padding:0; }} QPushButton#Card:hover {{ border-color:{theme.ACCENT_LINE}; }}")
            bl = QVBoxLayout(b)
            bl.setContentsMargins(16, 14, 16, 14)
            bl.setSpacing(6)
            ic = QLabel()
            ic.setPixmap(icons.pixmap("file", theme.ACCENT, 18))
            ic.setFixedSize(34, 34)
            ic.setAlignment(Qt.AlignCenter)
            ic.setStyleSheet(f"background:{theme.ACCENT_LIGHT}; border-radius:10px;")
            heads = [ln.strip("# ").strip() for ln in t.body.splitlines() if ln.startswith("#")][:4]
            body = label(f"<b style='font-size:15px'>{esc(t.name)}</b><br>"
                         f"<span style='color:{theme.MUTED}; font-size:13px'>{esc(t.description or '')}</span>"
                         + (f"<br><span style='color:#9ca3af; font-size:12px'>{esc(' · '.join(heads))}</span>"
                            if heads else ""), wrap=True, rich=True)
            for w in (ic, body):
                w.setAttribute(Qt.WA_TransparentForMouseEvents)
            bl.addWidget(ic)
            bl.addWidget(body)
            bl.addStretch(1)
            b.clicked.connect(lambda _=False, n=t.name: self._edit(n))
            self.grid.addWidget(b, i // cols, i % cols)
        new = QPushButton("  Neue Vorlage")
        new.setIcon(icons.icon("plus", theme.ACCENT, 18))
        new.setCursor(Qt.PointingHandCursor)
        new.setMinimumHeight(140)
        new.setStyleSheet(f"QPushButton {{ border:1.5px dashed #f4c2cb; background:transparent; border-radius:14px;"
                          f" color:{theme.ACCENT}; font-weight:600; }} QPushButton:hover {{ background:{theme.ACCENT_LIGHT}; }}")
        new.clicked.connect(lambda: self._edit(None, new=True))
        n = len(items)
        self.grid.addWidget(new, n // cols, n % cols)
        for c in range(cols):
            self.grid.setColumnStretch(c, 1)

    def _edit(self, name: str | None, new: bool = False) -> None:
        dlg = TemplateEditor(name, self)
        if new:
            dlg._new()
        dlg.exec()
        self.refresh()
        self.ctrl.templates_changed()

    def _restore(self) -> None:
        if QMessageBox.question(self, "Vorlagen wiederherstellen",
                                "Die mitgelieferten Vorlagen werden in den Originalzustand zurückgesetzt. "
                                "Eigene Vorlagen bleiben erhalten. Fortfahren?") == QMessageBox.Yes:
            templates.install_defaults(force=True)
            self.refresh()
            self.ctrl.templates_changed()
