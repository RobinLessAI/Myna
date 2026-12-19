"""Hintergrund-Threads, damit die Oberfläche während der Arbeit bedienbar bleibt."""
from __future__ import annotations

import copy
import threading
import traceback

from PySide6.QtCore import QThread, Signal

from .. import models
from ..models import DownloadCancelled, Profile
from ..templates import Template


class DownloadWorker(QThread):
    progress = Signal(object, object, str)   # fertig, gesamt (Bytes), Text
    failed = Signal(str)
    done = Signal()

    def __init__(self, profile: Profile | None, parent=None):
        """profile=None lädt nur das Modell für die Sprechererkennung."""
        super().__init__(parent)
        self.profile = profile
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        try:
            prog = lambda d, t, s: self.progress.emit(d, t, s)  # noqa: E731
            if self.profile is None:
                models.download_speaker(prog, self.cancel_event)
            else:
                models.download_profile(self.profile, prog, self.cancel_event)
            self.done.emit()
        except DownloadCancelled:
            self.failed.emit("Download abgebrochen. Beim nächsten Versuch geht er an derselben Stelle weiter.")
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.failed.emit(_friendly_download_error(e))


def _friendly_download_error(e: Exception) -> str:
    msg = str(e)
    name = type(e).__name__
    if "ProxyError" in name or "SSLError" in name or "403" in msg:
        return ("Der Download wurde blockiert – vermutlich durch eine Firewall oder einen "
                "Firmen-Proxy.\nBitte in einem anderen Netzwerk (z. B. zu Hause) erneut versuchen "
                "oder die IT bitten, huggingface.co und *.hf.co freizugeben.")
    if "ConnectionError" in name or "Timeout" in name or "NameResolution" in msg:
        return ("Keine Verbindung zum Download-Server (huggingface.co).\n"
                "Bitte Internetverbindung prüfen und erneut versuchen.")
    if isinstance(e, models.NotEnoughSpace) or "beschädigt" in msg:
        return msg
    if "No space" in msg or "Errno 28" in msg:
        return "Nicht genug Speicherplatz auf der Festplatte."
    return f"Download fehlgeschlagen: {msg}"


class PipelineWorker(QThread):
    """Transkribiert eine Datei und/oder fasst einen Text nach Vorlage zusammen."""

    status = Signal(str)
    progress = Signal(float)              # 0..1
    segment = Signal(float, str)          # Startzeit, neu erkannter Text (Live-Anzeige)
    transcript_ready = Signal(object)     # transcriber.Transcript (noch ohne Sprecher)
    speakers_ready = Signal(object, object)  # Transcript mit Sprechern, Stimmproben je Sprecher
    summary_token = Signal(str)
    summary_ready = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, profile: Profile, *, audio_path: str | None = None,
                 transcript_text: str | None = None, template: Template | None = None,
                 language: str = "de", timestamps: bool = True, summarizer=None,
                 speakers: str = "off", samples_dir=None, parent=None):
        super().__init__(parent)
        self.profile = profile
        self.summarizer = summarizer  # geteiltes, bereits geladenes Sprachmodell (optional)
        self.audio_path = audio_path
        self.transcript_text = transcript_text
        self.template = template
        self.language = language
        self.timestamps = timestamps
        self.speakers = speakers          # "off" | "auto" | "2" … "5"
        self.samples_dir = samples_dir
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        from .. import diarization, summarizer, transcriber

        try:
            text = self.transcript_text
            diarize = bool(self.audio_path) and self.speakers != "off" and models.speaker_installed()
            # Phasen teilen sich den Fortschrittsbalken
            tr_end = (0.55 if diarize else 0.6) if self.template else (0.85 if diarize else 1.0)
            spk_end = (0.65 if self.template else 1.0) if diarize else tr_end
            span = tr_end
            if self.audio_path:
                self.status.emit("Transkriptionsmodell wird geladen …")
                self.progress.emit(0.0)

                def on_seg(p: float, seg_text: str, start: float = 0.0) -> None:
                    self.progress.emit(p * span)
                    self.status.emit(f"Transkribiere … {int(p * 100)} %")
                    if seg_text:
                        self.segment.emit(start, seg_text)

                tr = transcriber.transcribe(self.audio_path, models.whisper_path(self.profile.whisper_key),
                                            self.language, on_seg, self.cancel_event)
                # Kopie an die Oberfläche: Die Sprecher werden hier im Hintergrund nachgetragen
                self.transcript_ready.emit(copy.deepcopy(tr))

                if diarize and tr.segments:
                    self.status.emit("Sprecher werden erkannt …")
                    num = None if self.speakers == "auto" else int(self.speakers)

                    def on_spk(p: float) -> None:
                        self.progress.emit(tr_end + p * (spk_end - tr_end))
                        self.status.emit(f"Sprecher werden erkannt … {int(p * 100)} %")

                    try:
                        d = diarization.diarize(self.audio_path, tr.segments, models.speaker_path(),
                                                self.samples_dir, num, on_spk, self.cancel_event)
                        if d.num_speakers >= 2 or num:
                            for seg, lab in zip(tr.segments, d.labels):
                                seg.speaker = lab
                            self.speakers_ready.emit(copy.deepcopy(tr), d.samples)
                        else:
                            # nur eine Stimme (z. B. Vortrag): keine „Sprecher 1:“-Beschriftung
                            if self.samples_dir:
                                import shutil
                                shutil.rmtree(self.samples_dir, ignore_errors=True)
                            self.status.emit("Eine Person erkannt")
                    except diarization.Cancelled:
                        raise transcriber.Cancelled()
                    except Exception:  # noqa: BLE001 – Transkript bleibt auch ohne Sprecher nutzbar
                        traceback.print_exc()
                        self.status.emit("Sprecher konnten nicht erkannt werden – weiter ohne Sprecher.")
                text = tr.text(self.timestamps)

            if self.template and text:
                base = spk_end if self.audio_path else 0.0
                rest = 1.0 - base
                summ = self.summarizer or summarizer.Summarizer(
                    models.llm_path(self.profile.llm), self.profile.n_ctx,
                    self.profile.llm.get("system_suffix", ""))

                def on_status(msg: str, p: float) -> None:
                    self.status.emit(msg)
                    self.progress.emit(base + p * rest)

                try:
                    result = summ.summarize(text, self.template, self.summary_token.emit,
                                            on_status, self.cancel_event)
                finally:
                    if self.summarizer is None:
                        summ.unload()
                self.summary_ready.emit(result)
            self.progress.emit(1.0)
            self.status.emit("Fertig")
        except (transcriber.Cancelled, summarizer.Cancelled):
            self.cancelled.emit()
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.failed.emit(_friendly_pipeline_error(e))


class AskWorker(QThread):
    """Beantwortet eine Frage zum Transkript."""

    status = Signal(str)
    token = Signal(str)
    answer_ready = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, summarizer, transcript: str, question: str,
                 history: list[tuple[str, str]], parent=None):
        super().__init__(parent)
        self.summ = summarizer
        self.transcript = transcript
        self.question = question
        self.history = history
        self.cancel_event = threading.Event()

    def cancel(self) -> None:
        self.cancel_event.set()

    def run(self) -> None:
        from .. import summarizer

        try:
            result = self.summ.answer(self.transcript, self.question, self.history,
                                      self.token.emit, lambda m, _p: self.status.emit(m),
                                      self.cancel_event)
            self.answer_ready.emit(result)
            self.status.emit("Fertig")
        except summarizer.Cancelled:
            self.cancelled.emit()
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.failed.emit(_friendly_pipeline_error(e))


def _friendly_pipeline_error(e: Exception) -> str:
    msg = str(e)
    low = msg.lower()
    if "invalid data" in low or "could not find codec" in low or "does not contain any stream" in low:
        return "Die Datei konnte nicht gelesen werden. Ist es wirklich eine Audio- oder Videodatei?"
    if "memory" in low or isinstance(e, MemoryError):
        return ("Nicht genug Arbeitsspeicher. Bitte andere Programme schließen oder unter "
                "Einstellungen → Leistungsprofil „Kompakt“ wählen.")
    return f"Es ist ein Fehler aufgetreten:\n{type(e).__name__}: {msg}"
