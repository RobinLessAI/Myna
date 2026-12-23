"""Arbeitsbereich: Start, Transkript (mit Sprechern), Zusammenfassung, Download."""
from __future__ import annotations

import time
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QEvent, QSize, Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QStackedWidget,
                               QTextBrowser, QTextEdit, QVBoxLayout, QWidget)

from .. import exporter
from ..transcriber import fmt_time
from . import icons, theme
from .widgets import SegBar, button, card, clear_layout, esc, hbox, icon_button, label

if TYPE_CHECKING:
    from .main_window import MainWindow

CUSTOM = "__eigene_anweisung__"

LANGUAGES = [("Deutsch", "de"), ("Automatisch erkennen", "auto"), ("Englisch", "en"),
             ("Französisch", "fr"), ("Spanisch", "es"), ("Italienisch", "it"),
             ("Niederländisch", "nl"), ("Polnisch", "pl"), ("Portugiesisch", "pt"),
             ("Türkisch", "tr"), ("Russisch", "ru"), ("Ukrainisch", "uk"), ("Arabisch", "ar")]

SPEAKER_OPTIONS = [("Automatisch", "auto"), ("2 Personen", "2"), ("3 Personen", "3"),
                   ("4 Personen", "4"), ("5 Personen", "5"), ("Aus", "off")]

FORMATS = [("Word", ".docx"), ("PDF", ".pdf"), ("Markdown", ".md"), ("Text", ".txt")]

CUSTOM_PLACEHOLDER = ("Schreibe, was das Sprachmodell mit dem Transkript machen soll, z. B.:\n"
                      "„Schreibe aus dem Gespräch einen LinkedIn-Beitrag mit höchstens 150 Wörtern.“")


def fill_templates(box: QComboBox, templates, select: str | None) -> None:
    box.blockSignals(True)
    box.clear()
    for t in templates:
        box.addItem(t.name, t.name)
    box.insertSeparator(box.count())
    box.addItem("Eigene Anweisung (freier Prompt)", CUSTOM)
    i = box.findData(select) if select else -1
    box.setCurrentIndex(max(0, i))
    box.blockSignals(False)


class DropZone(QFrame):
    def __init__(self, ctrl: "MainWindow"):
        super().__init__()
        self.ctrl = ctrl
        self.setObjectName("DropZone")
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setMinimumHeight(170)
        self.setAccessibleName("Audio- oder Videodatei wählen")
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(8)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("upload", theme.ACCENT, 24))
        ic.setFixedSize(48, 48)
        ic.setAlignment(Qt.AlignCenter)
        ic.setStyleSheet(f"background:{theme.ACCENT_LIGHT}; border-radius:14px;")
        lay.addWidget(ic, 0, Qt.AlignHCenter)
        self.title = label("Audio- oder Videodatei hierher ziehen", "H2")
        self.title.setAlignment(Qt.AlignCenter)
        self.sub = label("oder klicken zum Auswählen · MP3, WAV, M4A, MP4 …", "Muted")
        self.sub.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.title)
        lay.addWidget(self.sub)

    def set_file(self, path: str | None) -> None:
        if path:
            self.title.setText(Path(path).name)
            self.sub.setText("Klicken, um eine andere Datei zu wählen")
        else:
            self.title.setText("Audio- oder Videodatei hierher ziehen")
            self.sub.setText("oder klicken zum Auswählen · MP3, WAV, M4A, MP4 …")

    def _hover(self, on: bool) -> None:
        self.setProperty("hover", "true" if on else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, _e):  # noqa: N802
        if self.isEnabled():
            self.ctrl.choose_file(None)

    def dragEnterEvent(self, e):  # noqa: N802
        if e.mimeData().hasUrls() and self.isEnabled():
            e.acceptProposedAction()
            self._hover(True)

    def dragLeaveEvent(self, _e):  # noqa: N802
        self._hover(False)

    def dropEvent(self, e):  # noqa: N802
        self._hover(False)
        urls = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if urls:
            self.ctrl.choose_file(urls[0])


HEADING_PT = {1: 1.45, 2: 1.25, 3: 1.1, 4: 1.0}


def _style_document(doc) -> None:
    """Gut lesbare Abstände und Überschriften für die aus Markdown erzeugte Zusammenfassung."""
    from PySide6.QtGui import QColor, QTextBlockFormat, QTextCharFormat, QTextCursor

    base = doc.defaultFont().pointSizeF()
    if base <= 0:
        base = 10.0
    cur = QTextCursor(doc)
    cur.beginEditBlock()
    b = doc.begin()
    first = True
    while b.isValid():
        bf = QTextBlockFormat(b.blockFormat())
        level = bf.headingLevel()
        cur.setPosition(b.position())
        if level:
            bf.setTopMargin(0 if first else (16 if level <= 2 else 10))
            bf.setBottomMargin(6)
            cur.setPosition(b.position() + max(0, b.length() - 1), QTextCursor.KeepAnchor)
            cf = QTextCharFormat()
            cf.setFontPointSize(base * HEADING_PT.get(level, 1.0))
            cf.setFontWeight(700 if level <= 2 else 600)
            cf.setForeground(QColor(theme.TEXT if level <= 2 else theme.TEXT_2))
            cur.mergeCharFormat(cf)
        else:
            if not b.textList():
                bf.setBottomMargin(8)
            else:
                bf.setBottomMargin(3)
        bf.setLineHeight(135, 1)  # QTextBlockFormat.ProportionalHeight
        cur.setPosition(b.position())
        cur.setBlockFormat(bf)
        first = False
        b = b.next()
    cur.endEditBlock()


def _scroll(inner: QWidget) -> QScrollArea:
    sa = QScrollArea()
    sa.setWidgetResizable(True)
    sa.setFrameShape(QFrame.NoFrame)
    sa.setWidget(inner)
    inner.setObjectName("Content")
    sa.setObjectName("Content")
    return sa


class CardArea(QScrollArea):
    """Sprecherkarten: so hoch wie nötig, höchstens das halbe Fenster – dann wird gescrollt.

    Erkennt die KI viele Sprecher, bliebe sonst kein Platz für das Transkript."""

    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        inner.setObjectName("SpkCards")
        inner.setStyleSheet("#SpkCards { background:#fff; }")
        self.grid = QGridLayout(inner)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(12)
        self.setWidget(inner)

    def fit(self) -> None:
        width = self.viewport().width()
        need = self.grid.heightForWidth(width) if self.grid.hasHeightForWidth() else self.grid.sizeHint().height()
        self.setFixedHeight(max(1, min(need, self.window().height() // 2)))

    def eventFilter(self, obj, e) -> bool:  # noqa: N802 – QScrollArea beobachtet so den Inhalt
        done = super().eventFilter(obj, e)
        if e.type() == QEvent.LayoutRequest:    # neue Karten oder andere Texte
            self.fit()
        return done

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.fit()


class WorkView(QWidget):
    def __init__(self, ctrl: "MainWindow"):
        super().__init__()
        self.ctrl = ctrl
        self._spk_version = -1
        self._speaker_widgets: list[dict] = []
        self._render_ms = 0.0       # Dauer der letzten Anzeige des Transkripts
        self._render_timer = QTimer(self, singleShot=True)
        self._render_timer.timeout.connect(self.render_transcript)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ---- Kopfzeile -------------------------------------------------
        head = QFrame()
        head.setObjectName("Header")
        hl = QGridLayout(head)
        hl.setContentsMargins(20, 12, 20, 12)
        left = QHBoxLayout()
        left.setSpacing(8)
        self.back_btn = icon_button("back", "Zurück zum Archiv", lambda: ctrl.navigate("archive"), box=30)
        self.back_btn.setStyleSheet(f"QPushButton {{ border:1px solid {theme.BORDER}; background:#fff; }}")
        left.addWidget(self.back_btn)
        tbox = QVBoxLayout()
        tbox.setSpacing(1)
        self.title = label("Neue Aufnahme", "H1")
        self.meta = label("", "Small")
        self.meta.setAccessibleName("Status")
        tbox.addWidget(self.title)
        tbox.addWidget(self.meta)
        left.addLayout(tbox, 1)
        lw = QWidget()
        lw.setLayout(left)
        lw.setMinimumWidth(180)
        hl.addWidget(lw, 0, 0)
        self.seg = SegBar([("tr", "Transkript"), ("sum", "Zusammenfassung"), ("dl", "Download")])
        self.seg.changed.connect(ctrl.set_seg)
        hl.addWidget(self.seg, 0, 1, Qt.AlignCenter)
        right = QHBoxLayout()
        right.setSpacing(10)
        right.addStretch(1)
        self.busy_lbl = label("", "Muted")
        self.cancel_btn = button("Abbrechen", slot=ctrl.cancel)
        self.done_chip = QLabel()
        self.done_chip.setText("✓ Fertig")
        self.done_chip.setStyleSheet(f"color:#047857; background:{theme.OK_BG}; border-radius:12px; padding:4px 10px;"
                                     " font-size:13px;")
        right.addWidget(self.busy_lbl)
        right.addWidget(self.cancel_btn)
        right.addWidget(self.done_chip)
        rw = QWidget()
        rw.setLayout(right)
        rw.setMinimumWidth(180)
        hl.addWidget(rw, 0, 2)
        hl.setColumnStretch(0, 1)
        hl.setColumnStretch(2, 1)
        root.addWidget(head)
        self.bar = QProgressBar()
        self.bar.setRange(0, 1000)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(3)
        root.addWidget(self.bar)

        self.pages = QStackedWidget()
        root.addWidget(self.pages, 1)
        self._build_start()
        self._build_transcript()
        self._build_summary()
        self._build_download()

    def resizeEvent(self, e) -> None:  # noqa: N802
        super().resizeEvent(e)
        self.spk_cards.fit()

    # ================================================================ Start
    def _build_start(self) -> None:
        inner = QWidget()
        outer = QVBoxLayout(inner)
        outer.setContentsMargins(24, 28, 24, 28)
        col = QVBoxLayout()
        col.setSpacing(14)
        wrap = QHBoxLayout()
        wrap.addStretch(1)
        cw = QWidget()
        cw.setLayout(col)
        cw.setMaximumWidth(760)
        cw.setMinimumWidth(420)
        wrap.addWidget(cw, 4)
        wrap.addStretch(1)
        outer.addLayout(wrap)
        outer.addStretch(1)

        self.drop = DropZone(self.ctrl)
        col.addWidget(self.drop)
        orrow = QHBoxLayout()
        l1, l2 = QFrame(), QFrame()
        for ln in (l1, l2):
            ln.setFixedHeight(1)
            ln.setStyleSheet(f"background:{theme.BORDER_SOFT};")
        oder = label("oder", "Small")
        orrow.addWidget(l1, 1)
        orrow.addWidget(oder)
        orrow.addWidget(l2, 1)
        col.addLayout(orrow)
        self.rec_btn = button("Meeting aufnehmen", icon="dot", color=theme.REC_RED,
                              slot=lambda: self.ctrl.navigate("record"), size=12)
        self.rec_btn.setStyleSheet("QPushButton { font-weight:600; padding:9px 16px; }")
        col.addWidget(self.rec_btn, 0, Qt.AlignHCenter)

        opts = card()
        ol = QVBoxLayout(opts)
        ol.setContentsMargins(16, 14, 16, 16)
        ol.setSpacing(12)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(4)
        self.lang = QComboBox()
        for text, code in LANGUAGES:
            self.lang.addItem(text, code)
        self.lang.currentIndexChanged.connect(lambda: self.ctrl.set_option("language", self.lang.currentData()))
        self.tpl = QComboBox()
        self.tpl.currentIndexChanged.connect(lambda: self.ctrl.set_template(self.tpl.currentData()))
        self.spk = QComboBox()
        for text, code in SPEAKER_OPTIONS:
            self.spk.addItem(text, code)
        self.spk.currentIndexChanged.connect(lambda: self.ctrl.set_option("speakers", self.spk.currentData()))
        for c, (title, box) in enumerate((("Sprache der Aufnahme", self.lang),
                                          ("Vorlage für die Zusammenfassung", self.tpl),
                                          ("Sprecher erkennen", self.spk))):
            t = label(title, "Small")
            t.setStyleSheet(f"color:{theme.TEXT_2}; font-size:12px; font-weight:500;")
            t.setBuddy(box)
            box.setAccessibleName(title)
            grid.addWidget(t, 0, c)
            grid.addWidget(box, 1, c)
            grid.setColumnStretch(c, 1)
        ol.addLayout(grid)
        self.start_custom = QPlainTextEdit()
        self.start_custom.setPlaceholderText(CUSTOM_PLACEHOLDER)
        self.start_custom.setFixedHeight(80)
        self.start_custom.setAccessibleName("Eigene Anweisung")
        self.start_custom.textChanged.connect(lambda: self.ctrl.set_custom(self.start_custom.toPlainText(), self))
        ol.addWidget(self.start_custom)
        self.spk_hint = label("", "Small", wrap=True)
        ol.addWidget(self.spk_hint)
        self.only_btn = button("Nur transkribieren", slot=lambda: self.ctrl.run(True, False))
        self.full_btn = button("Transkribieren und zusammenfassen", "Primary", "sparkle",
                               slot=lambda: self.ctrl.run(True, True))
        ol.addLayout(hbox(None, self.only_btn, self.full_btn))
        col.addWidget(opts)
        self.pages.addWidget(_scroll(inner))

    # =========================================================== Transkript
    def _build_transcript(self) -> None:
        page = QWidget()
        page.setObjectName("Content")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)

        self.spk_panel = QFrame()
        self.spk_panel.setStyleSheet(f"QFrame#SpkPanel {{ background:#fff; border-bottom:1px solid {theme.BORDER_SOFT}; }}")
        self.spk_panel.setObjectName("SpkPanel")
        pl = QVBoxLayout(self.spk_panel)
        pl.setContentsMargins(24, 14, 24, 14)
        pl.setSpacing(10)
        top = QHBoxLayout()
        tl = QVBoxLayout()
        tl.setSpacing(2)
        tl.addWidget(label("Wer spricht? Namen vergeben", "H2"))
        tl.addWidget(label("Hör dir die Stimmproben an und vergib Namen. Gehören zwei Karten zur selben Person, "
                           "führe sie zusammen.", "Small", wrap=True))
        top.addLayout(tl, 1)
        self.undo_btn = button("Rückgängig", "Ghost", "undo", slot=self.ctrl.undo_merge,
                               tip="Letztes Zusammenführen zurücknehmen")
        top.addWidget(self.undo_btn, 0, Qt.AlignTop)
        self.panel_done = button("Fertig", slot=lambda: self.ctrl.set_panel(False))
        top.addWidget(self.panel_done, 0, Qt.AlignTop)
        pl.addLayout(top)
        self.spk_cards = CardArea()
        self.spk_grid = self.spk_cards.grid
        pl.addWidget(self.spk_cards)
        lay.addWidget(self.spk_panel)

        self.spk_bar = QFrame()
        self.spk_bar.setObjectName("SpkPanel")
        self.spk_bar.setStyleSheet(self.spk_panel.styleSheet())
        bl = QHBoxLayout(self.spk_bar)
        bl.setContentsMargins(24, 8, 24, 8)
        ic = QLabel()
        ic.setPixmap(icons.pixmap("users", theme.MUTED, 16))
        bl.addWidget(ic)
        self.spk_bar_text = label("", "Muted")
        bl.addWidget(self.spk_bar_text, 1)
        bl.addWidget(button("Sprecher bearbeiten", "Ghost", "edit", slot=lambda: self.ctrl.set_panel(True)))
        lay.addWidget(self.spk_bar)

        tools = QHBoxLayout()
        tools.setContentsMargins(24, 10, 24, 6)
        tools.setSpacing(10)
        self.ts_check = QCheckBox("Zeitstempel")
        self.ts_check.toggled.connect(lambda on: self.ctrl.set_option("timestamps", on))
        tools.addWidget(self.ts_check)
        tools.addStretch(1)
        self.tr_info = label("", "Small")
        tools.addWidget(self.tr_info)
        self.listen_btn = button("Anhören", slot=lambda: self.ctrl.player_bar.toggle(self.ctrl.entry))
        tools.addWidget(self.listen_btn)
        tools.addWidget(button("Kopieren", icon="copy", slot=lambda: self.ctrl.copy("transcript")))
        lay.addLayout(tools)

        self.tr_view = QTextBrowser()
        self.tr_view.setOpenLinks(False)
        self.tr_view.setStyleSheet("QTextBrowser { background:transparent; padding: 4px 18px 18px 18px; }")
        self.tr_view.document().setDocumentMargin(8)
        self.tr_view.setAccessibleName("Transkript")
        lay.addWidget(self.tr_view, 1)
        self.pages.addWidget(page)

    def rebuild_speakers(self) -> None:
        """Karten für die Sprecher neu aufbauen (nur wenn sich Sprecher oder Proben ändern)."""
        clear_layout(self.spk_grid)
        self._speaker_widgets = []
        c = self.ctrl
        tr = c.transcript
        if not tr or not tr.has_speakers:
            return
        stats = c.speaker_stats()
        cols = 3 if len(stats) >= 3 else max(1, len(stats))
        for i, st in enumerate(stats):
            dot, fg, bg = theme.speaker_color(i)
            box = card()
            bl = QVBoxLayout(box)
            bl.setContentsMargins(14, 12, 14, 12)
            bl.setSpacing(8)
            head = QHBoxLayout()
            d = QLabel()
            d.setFixedSize(10, 10)
            d.setStyleSheet(f"background:{dot}; border-radius:5px;")
            head.addWidget(d)
            t = label(f"Sprecher {i + 1}", "H2")
            t.setStyleSheet(f"color:{fg}; font-weight:650;")
            head.addWidget(t)
            head.addStretch(1)
            head.addWidget(label(f"{st['share']} % · {st['count']} Abschnitt{'e' if st['count'] != 1 else ''}",
                                 "Small"))
            bl.addLayout(head)
            share = QProgressBar()
            share.setRange(0, 100)
            share.setValue(st["share"])
            share.setTextVisible(False)
            share.setFixedHeight(5)
            share.setStyleSheet(f"QProgressBar {{ background:#f1f2f6; border-radius:2px; }}"
                                f"QProgressBar::chunk {{ background:{dot}; border-radius:2px; }}")
            bl.addWidget(share)
            row = QHBoxLayout()
            play = QPushButton()
            play.setFixedSize(34, 34)
            play.setCursor(Qt.PointingHandCursor)
            play.setStyleSheet(f"QPushButton {{ border:none; border-radius:17px; background:{bg}; }}"
                               f"QPushButton:hover {{ background:{dot}33; }}")
            play.clicked.connect(lambda _=False, k=i: c.play_sample(k))
            row.addWidget(play, 0, Qt.AlignTop)
            quote = label("", "Small", wrap=True)
            quote.setStyleSheet(f"color:{theme.TEXT_2}; font-size:12px;")
            row.addWidget(quote, 1)
            bl.addLayout(row)
            other = button("", "Ghost", "refresh", slot=lambda _=False, k=i: c.next_sample(k), size=14)
            other.setStyleSheet("QPushButton { font-size:12px; padding:4px 8px; }")
            bl.addWidget(other, 0, Qt.AlignLeft)
            bl.addStretch(1)
            if len(stats) > 1:
                bl.addWidget(self._merge_button(i, len(stats)), 0, Qt.AlignLeft)
            name = QLineEdit()
            name.setPlaceholderText("Name, z. B. Anna")
            name.setAccessibleName(f"Name für Sprecher {i + 1}")
            name.setText(tr.speaker_names[i] if i < len(tr.speaker_names) else "")
            name.textEdited.connect(lambda text, k=i: c.set_speaker_name(k, text))
            bl.addWidget(name)
            auto = label("Von der KI aus dem Gespräch erkannt – bitte prüfen", "Small", wrap=True)
            auto.setStyleSheet(f"color:{theme.ACCENT_DARK}; font-size:11px;")
            auto.setVisible(i in tr.auto_names)
            name.textEdited.connect(lambda _t, w=auto: w.hide())
            bl.addWidget(auto)
            self.spk_grid.addWidget(box, i // cols, i % cols)
            self._speaker_widgets.append({"play": play, "quote": quote, "other": other, "name": name})
        for k in range(3):      # auch Spalten zurücksetzen, die jetzt nicht mehr gebraucht werden
            self.spk_grid.setColumnStretch(k, int(k < cols))
        self.update_samples()

    def _merge_button(self, i: int, count: int) -> QPushButton:
        c = self.ctrl
        b = button("Zusammenführen mit …", "Ghost", "merge", size=14)
        b.setStyleSheet("QPushButton { font-size:12px; padding:4px 8px; }"
                        "QPushButton::menu-indicator { image:none; width:0; }")
        b.setAccessibleName(f"Sprecher {i + 1} mit einem anderen Sprecher zusammenführen")
        menu = QMenu(b)
        for k in range(count):
            if k != i:
                # Erst nach dem Klick ausführen: Dabei werden die Karten samt diesem Menü neu gebaut
                act = menu.addAction("", lambda k=k: QTimer.singleShot(0, lambda: c.merge_speakers(i, k)))
                act.setIcon(icons.icon("dot", theme.speaker_color(k)[0], 14))
        menu.aboutToShow.connect(lambda: self._name_merge_menu(menu, i))
        b.setMenu(menu)
        return b

    def _name_merge_menu(self, menu: QMenu, i: int) -> None:
        """Namen können seit dem Aufbau der Karten geändert worden sein."""
        tr = self.ctrl.transcript
        others = [k for k in range(len(self._speaker_widgets)) if k != i]
        for act, k in zip(menu.actions(), others):
            name = tr.speaker_name(k)
            text = name if name == f"Sprecher {k + 1}" else f"{name} (Sprecher {k + 1})"
            act.setText(text.replace("&", "&&"))

    def update_play(self) -> None:
        e = self.ctrl.entry
        on = e is not None and self.ctrl.player_bar.is_playing(e.id)
        self.listen_btn.setVisible(e is not None and bool(e.source))
        self.listen_btn.setText("Anhalten" if on else "Anhören")
        self.listen_btn.setIcon(icons.icon("pause" if on else "play", theme.TEXT_2, 16))
        self.listen_btn.setToolTip("Aufnahme anhalten" if on else "Komplette Aufnahme anhören")

    def update_samples(self) -> None:
        c = self.ctrl
        for i, w in enumerate(self._speaker_widgets):
            info = c.sample_info(i)
            playing = c.playing_speaker == i
            w["play"].setIcon(icons.icon("pause" if playing else "play", theme.speaker_color(i)[1], 16))
            w["play"].setToolTip("Stimmprobe anhalten" if playing else "Stimmprobe anhören")
            w["play"].setAccessibleName(w["play"].toolTip() + f" (Sprecher {i + 1})")
            w["play"].setEnabled(info is not None)
            if info:
                w["quote"].setText(f"„{info['text']}“\n{info['time']} · {info['secs']} s")
                w["other"].setText(f"Andere Stimmprobe ({info['pos']}/{info['total']})")
                w["other"].setVisible(info["total"] > 1)
            else:
                w["quote"].setText("Keine Stimmprobe verfügbar.")
                w["other"].hide()

    # ======================================================= Zusammenfassung
    def _build_summary(self) -> None:
        page = QWidget()
        page.setObjectName("Content")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(24, 14, 24, 14)
        lay.setSpacing(10)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.sum_tpl = QComboBox()
        self.sum_tpl.setMinimumWidth(240)
        self.sum_tpl.setAccessibleName("Vorlage")
        self.sum_tpl.currentIndexChanged.connect(lambda: self.ctrl.set_template(self.sum_tpl.currentData()))
        row.addWidget(self.sum_tpl)
        self.sum_btn = button("Zusammenfassen", "Primary", "sparkle", slot=lambda: self.ctrl.run(False, True))
        row.addWidget(self.sum_btn)
        row.addStretch(1)
        row.addWidget(button("Kopieren", icon="copy", slot=lambda: self.ctrl.copy("summary")))
        lay.addLayout(row)
        self.sum_custom = QPlainTextEdit()
        self.sum_custom.setPlaceholderText(CUSTOM_PLACEHOLDER)
        self.sum_custom.setFixedHeight(80)
        self.sum_custom.setAccessibleName("Eigene Anweisung")
        self.sum_custom.textChanged.connect(lambda: self.ctrl.set_custom(self.sum_custom.toPlainText(), self))
        lay.addWidget(self.sum_custom)
        self.banner = QFrame()
        self.banner.setObjectName("Banner")
        bl = QHBoxLayout(self.banner)
        bl.setContentsMargins(12, 8, 8, 8)
        self.banner_text = label("", wrap=True)
        self.banner_text.setStyleSheet(f"color:{theme.ACCENT_DARK}; font-size:13px;")
        bl.addWidget(self.banner_text, 1)
        self.banner_btn = button("", slot=self._banner_action)
        bl.addWidget(self.banner_btn)
        lay.addWidget(self.banner)
        self.sum_view = QTextEdit()
        self.sum_view.setAccessibleName("Zusammenfassung")
        self.sum_view.setStyleSheet(f"QTextEdit {{ background:#fff; border:1px solid {theme.BORDER_SOFT}; "
                                    "border-radius:14px; padding:14px 18px; }")
        self.sum_view.document().setDefaultStyleSheet(
            "table { border-collapse: collapse; } td, th { border: 1px solid #e5e7eb; padding: 6px 8px; }"
            "h1, h2 { color:#111827; } h3 { color:#374151; }")
        self.sum_view.textChanged.connect(self.ctrl.summary_edited)
        lay.addWidget(self.sum_view, 1)
        self.pages.addWidget(page)
        self._banner_kind = ""

    def _banner_action(self) -> None:
        if self._banner_kind == "names":
            self.ctrl.run(False, True)
        elif self._banner_kind == "auto":
            self.ctrl.review_auto_names()
        elif self._banner_kind == "speakers":
            self.ctrl.set_seg("tr")
            self.ctrl.set_panel(True)

    # ============================================================= Download
    def _build_download(self) -> None:
        inner = QWidget()
        outer = QVBoxLayout(inner)
        outer.setContentsMargins(24, 24, 24, 24)
        self.dl_col = QVBoxLayout()
        self.dl_col.setSpacing(12)
        wrap = QHBoxLayout()
        wrap.addStretch(1)
        cw = QWidget()
        cw.setLayout(self.dl_col)
        cw.setMaximumWidth(760)
        cw.setMinimumWidth(420)
        wrap.addWidget(cw, 4)
        wrap.addStretch(1)
        outer.addLayout(wrap)
        outer.addStretch(1)
        self.dl_cards = {}
        for key, title in (("transcript", "Transkript"), ("summary", "Zusammenfassung"), ("source", "Originaldatei")):
            box = card()
            bl = QHBoxLayout(box)
            bl.setContentsMargins(16, 14, 16, 14)
            bl.setSpacing(14)
            ic = QLabel()
            ic.setFixedSize(40, 40)
            ic.setAlignment(Qt.AlignCenter)
            colors = {"transcript": ("#eef2ff", "#4f46e5"), "summary": (theme.ACCENT_LIGHT, theme.ACCENT),
                      "source": ("#f3f4f6", theme.TEXT_2)}[key]
            ic.setPixmap(icons.pixmap("wave" if key == "source" else "file", colors[1], 20))
            ic.setStyleSheet(f"background:{colors[0]}; border-radius:11px;")
            bl.addWidget(ic, 0, Qt.AlignTop)
            tx = QVBoxLayout()
            tx.setSpacing(2)
            t = label(title, "H2")
            desc = label("", "Small", wrap=True)
            tx.addWidget(t)
            tx.addWidget(desc)
            chips = QHBoxLayout()
            chips.setSpacing(6)
            btns = []
            if key == "source":
                b = button("Im Ordner zeigen", "Chip", "folder", slot=self.ctrl.reveal_source, size=13)
                chips.addWidget(b)
                btns.append(b)
            else:
                for text, ext in FORMATS:
                    b = button(text, "Chip", "download", slot=lambda _=False, k=key, e=ext: self.ctrl.save(k, e),
                               size=13)
                    b.setAccessibleName(f"{title} als {text} speichern")
                    chips.addWidget(b)
                    btns.append(b)
            chips.addStretch(1)
            tx.addSpacing(6)
            tx.addLayout(chips)
            bl.addLayout(tx, 1)
            self.dl_col.addWidget(box)
            self.dl_cards[key] = (desc, btns)
        self.pages.addWidget(_scroll(inner))

    # ============================================================ Anzeige
    def refresh(self, typing: bool = False) -> None:
        """typing: gerade wird getippt, das Transkript darf kurz nachhinken."""
        c = self.ctrl
        busy = c.busy
        has_tr = c.transcript is not None or (c.phase == "tr" and c.live_lines)
        self.title.setText(c.doc_title())
        self.meta.setText(c.doc_meta())
        self.back_btn.setVisible(c.entry is not None)
        self.seg.set_current(c.seg)
        self.seg.setEnabled(not c.recording)
        self.busy_lbl.setVisible(busy)
        self.busy_lbl.setText(f"{int(c.progress * 100)} %")
        self.cancel_btn.setVisible(busy and c.worker_kind == "pipeline")
        self.done_chip.setVisible(not busy and c.phase == "done")
        self.bar.setValue(int(c.progress * 1000) if busy else 0)

        # welche Seite?
        if c.seg == "tr":
            show_start = not has_tr and c.phase not in ("tr",)
            self.pages.setCurrentIndex(0 if show_start else 1)
        elif c.seg == "sum":
            self.pages.setCurrentIndex(2)
        else:
            self.pages.setCurrentIndex(3)

        # Start
        self.drop.set_file(c.file)
        locked = busy or c.recording
        for w in (self.drop, self.lang, self.tpl, self.spk, self.rec_btn):
            w.setEnabled(not locked)
        self.only_btn.setEnabled(not locked and bool(c.file))
        self.full_btn.setEnabled(not locked and bool(c.file))
        self._sync_combo(self.lang, c.settings.get("language", "de"))
        self._sync_combo(self.spk, c.settings.get("speakers", "auto"))
        custom = c.settings.get("template") == CUSTOM
        self.start_custom.setVisible(custom)
        self.sum_custom.setVisible(custom)
        self._sync_text(self.start_custom, c.settings.get("custom_prompt", ""))
        self._sync_text(self.sum_custom, c.settings.get("custom_prompt", ""))
        hint = c.speaker_hint()
        self.spk_hint.setText(hint)
        self.spk_hint.setVisible(bool(hint))

        # Transkript
        tr = c.transcript
        has_spk = bool(tr and tr.has_speakers)
        if c.speaker_version != self._spk_version:
            self._spk_version = c.speaker_version
            self.rebuild_speakers()
        self.spk_panel.setVisible(has_spk and c.panel_open and not busy)
        self.spk_bar.setVisible(has_spk and (not c.panel_open or busy))
        self.undo_btn.setVisible(bool(c.merges))
        self.update_play()
        if has_spk:
            names = c.participants()
            self.spk_bar_text.setText(f"{len(names)} Sprecher erkannt: " + ", ".join(names))
        self.ts_check.blockSignals(True)
        self.ts_check.setChecked(bool(c.settings.get("timestamps", True)))
        self.ts_check.blockSignals(False)
        self.tr_info.setText(c.transcript_info())
        if typing:
            self.render_transcript_later()
        else:
            self.render_transcript()

        # Zusammenfassung
        self._sync_combo(self.tpl, c.settings.get("template"))
        self._sync_combo(self.sum_tpl, c.settings.get("template"))
        self.sum_tpl.setEnabled(not locked)
        self.sum_btn.setEnabled(not locked and tr is not None)
        self.sum_btn.setText("Neu zusammenfassen" if c.summary_md else "Zusammenfassen")
        kind, text, btn = c.banner()
        self._banner_kind = kind
        self.banner.setVisible(bool(kind))
        self.banner_text.setText(text)
        self.banner_btn.setText(btn)
        self.banner_btn.setVisible(bool(btn))
        self.sum_view.setReadOnly(busy)

        # Download
        desc, btns = self.dl_cards["transcript"]
        desc.setText(c.transcript_info() or "Noch kein Transkript")
        for b in btns:
            b.setEnabled(tr is not None and not busy)
        desc, btns = self.dl_cards["summary"]
        desc.setText(c.summary_label or "Noch keine Zusammenfassung")
        for b in btns:
            b.setEnabled(bool(c.summary_md) and not busy)
        desc, btns = self.dl_cards["source"]
        src = c.source_path()
        desc.setText(src or "Keine Datei gewählt")
        for b in btns:
            b.setEnabled(bool(src) and Path(src).exists())

    def _sync_combo(self, box: QComboBox, value) -> None:
        i = box.findData(value)
        if i >= 0 and box.currentIndex() != i:
            box.blockSignals(True)
            box.setCurrentIndex(i)
            box.blockSignals(False)

    @staticmethod
    def _sync_text(edit: QPlainTextEdit, text: str) -> None:
        if edit.toPlainText() != text and not edit.hasFocus():
            edit.blockSignals(True)
            edit.setPlainText(text)
            edit.blockSignals(False)

    def render_transcript_later(self) -> None:
        """Für viele Änderungen hintereinander (neue Sätze, Tippen eines Namens): gebündelt anzeigen.

        Bei langen Transkripten dauert das Anzeigen über 100 ms. Die Pause wächst deshalb mit, sodass
        die Oberfläche höchstens etwa ein Zehntel der Zeit damit beschäftigt ist.
        """
        if not self._render_timer.isActive():
            self._render_timer.start(min(1500, max(60, int(self._render_ms * 10))))

    def render_transcript(self) -> None:
        self._render_timer.stop()
        t0 = time.perf_counter()
        self._render_transcript()
        self._render_ms = (time.perf_counter() - t0) * 1000

    def _render_transcript(self) -> None:
        c = self.ctrl
        ts = bool(c.settings.get("timestamps", True))
        tr = c.transcript
        parts = []
        if tr is None and c.live_lines:
            for start, text in c.live_lines:
                parts.append(self._line(None, "", start if ts else None, text))
            parts.append(f"<p style='color:{theme.MUTED}'><i>… wird transkribiert …</i></p>")
        elif tr is not None:
            if tr.has_speakers:
                cur = None
                for s in tr.segments:
                    owner = c.speaker_owner(s.speaker)
                    if cur and cur[0] == owner:
                        cur[2].append(s.text)
                    else:
                        if cur:
                            parts.append(self._line(*cur[:2], cur[3], " ".join(cur[2])))
                        cur = [owner, tr.speaker_name(owner), [s.text], s.start if ts else None]
                if cur:
                    parts.append(self._line(*cur[:2], cur[3], " ".join(cur[2])))
            else:
                for s in tr.segments:
                    parts.append(self._line(None, "", s.start if ts else None, s.text))
        html = "".join(parts)
        if html != getattr(self, "_last_html", None):
            sb = self.tr_view.verticalScrollBar()
            at_end = sb.value() >= sb.maximum() - 4
            pos = sb.value()
            self.tr_view.setHtml(f"<div style='font-size:14px; line-height:150%'>{html}</div>")
            self._last_html = html
            sb.setValue(sb.maximum() if (at_end and c.phase == "tr") else pos)

    @staticmethod
    def _line(spk, name: str, start, text: str) -> str:
        head = []
        if name:
            fg = theme.speaker_color(spk)[1]
            head.append(f"<span style='color:{fg}; font-weight:600'>{esc(name)}</span>")
        if start is not None:
            head.append(f"<span style='color:#9ca3af; font-size:12px'>{fmt_time(start)}</span>")
        h = ("&nbsp;&nbsp;".join(head) + "<br>") if head else ""
        return f"<p style='margin:0 0 12px 0'>{h}<span style='color:{theme.TEXT}'>{esc(text)}</span></p>"

    def show_summary(self, md: str, scroll_end: bool = False) -> None:
        self.sum_view.blockSignals(True)
        self.sum_view.setMarkdown(exporter.qt_markdown(md))
        _style_document(self.sum_view.document())
        self.sum_view.document().setModified(False)
        self.sum_view.blockSignals(False)
        if scroll_end:
            sb = self.sum_view.verticalScrollBar()
            sb.setValue(sb.maximum())
