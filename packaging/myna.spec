# PyInstaller-Bauanleitung für Windows, macOS (Apple-Chip und Intel) und Linux.
# Aufruf aus dem Projektordner:  pyinstaller packaging/myna.spec --noconfirm
import os
import re
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_dynamic_libs

ROOT = Path(SPECPATH).parent
APP_NAME = "Myna"
VERSION = os.environ.get("APP_VERSION", "1.0.0")

datas = [
    (str(ROOT / "models.json"), "."),
    (str(ROOT / "vorlagen"), "vorlagen"),
    (str(ROOT / "myna" / "assets"), "myna/assets"),
    (str(ROOT / "THIRD_PARTY_LICENSES.md"), "."),
    (str(ROOT / "packaging" / "icon.png"), "."),
]
binaries = []
hiddenimports = []
for pkg in ("faster_whisper", "ctranslate2", "llama_cpp", "av", "tokenizers", "docx", "soundcard", "livekit"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h
# onnxruntime: nur die Laufzeit (für Silero VAD und WeSpeaker), nicht die Entwicklerwerkzeuge
binaries += collect_dynamic_libs("onnxruntime")

# macOS: Hilfsprogramm für Computer-Audio (wird im Workflow mit swiftc gebaut)
helper = ROOT / "build" / "myna-systemaudio"
if sys.platform == "darwin" and helper.exists():
    binaries.append((str(helper), "."))

a = Analysis(
    [str(ROOT / "run.py")],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "matplotlib", "torch", "tensorflow", "IPython", "pytest",
              "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.Qt3DCore",
              "PySide6.QtQuick", "PySide6.QtQml", "PySide6.QtMultimedia", "PySide6.QtCharts",
              "PySide6.QtDataVisualization", "PySide6.QtPdf",
              # nicht gebraucht: Bildbibliothek (nur für Video-Funktionen von PyAV), Hugging-Face-Upload,
              # Werkzeuge zum Umwandeln/Optimieren von Modellen
              "PIL", "hf_xet", "onnxruntime.transformers", "onnxruntime.tools", "onnxruntime.quantization",
              "ctranslate2.converters", "llama_cpp.server", "sympy"],
    noarchive=False,
)


def _keep(dest: str) -> bool:
    """Teile entfernen, die Myna nie lädt – spart Platz, ohne etwas zu verändern."""
    d = dest.replace("\\", "/")
    name = d.rsplit("/", 1)[-1]
    low = name.lower()
    # Qt Quick/QML (nur für die Bildschirmtastatur) und Qt PDF (nur als Bildformat)
    if re.search(r"Qt6?(Quick|Qml|VirtualKeyboard|Pdf)", d) or "virtualkeyboard" in low:
        return False
    # Bildformate: Myna nutzt nur SVG (Symbole) und ICO (Windows); PNG ist in Qt eingebaut
    if "/imageformats/" in d and not re.search(r"q(svg|ico)", low):
        return False
    # Übersetzungen: nur Deutsch für Standard-Schaltflächen („Ja“, „Nein“, „Abbrechen“)
    if "/translations/" in d and low.endswith(".qm") and low != "qtbase_de.qm":
        return False
    # llama.cpp: Bild-Erweiterung (multimodal) wird nie geladen
    if "mtmd" in low:
        return False
    if "livekit/rtc/resources/jupyter-html" in d:
        return False
    if sys.platform.startswith("linux"):
        # Kopie der ONNX-Laufzeit für die C-Schnittstelle; das Python-Modul enthält sie bereits
        if d.startswith("onnxruntime/capi/libonnxruntime.so"):
            return False
        # llama.cpp: jede Bibliothek liegt dreifach bei (.so, .so.1, .so.1.0.0) – geladen werden
        # libllama.so (per Name) und die .so.1-Abhängigkeiten
        if d.startswith("llama_cpp/lib/"):
            if re.search(r"\.so\.\d+\.\d+\.\d+$", name) or name == "libllama.so.1":
                return False
            if name.endswith(".so") and name != "libllama.so":
                return False
    return True


a.binaries = [x for x in a.binaries if _keep(x[0])]
a.datas = [x for x in a.datas if _keep(x[0])]
pyz = PYZ(a.pure)
# Linux: Debug-Informationen aus den Bibliotheken entfernen (spart rund 60 MB, ändert nichts am Verhalten).
# Unter macOS nicht, weil das die Signaturen der Bibliotheken ungültig machen würde.
STRIP = sys.platform.startswith("linux")

# PyInstaller wandelt PNG mit Pillow in .ico/.icns um. Der Mac bekommt eine eigene Fassung
# nach Apples Raster (Kachel mit Rand und Schatten), sonst wirkt das Symbol im Dock zu groß.
icon = str(ROOT / "packaging" / ("icon_mac.png" if sys.platform == "darwin" else "icon.png"))

# Mac: festes Zertifikat, falls hinterlegt (packaging/macos/signatur.sh). Sonst signiert PyInstaller
# ad hoc, und macOS verlangt die Mikrofon-Freigabe nach jedem Update neu.
SIGN_IDENTITY = os.environ.get("MAC_SIGN_IDENTITY") or None
ENTITLEMENTS = str(ROOT / "packaging" / "macos" / "entitlements.plist") if SIGN_IDENTITY else None

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name=APP_NAME,
    console=False,
    icon=icon,
    strip=STRIP,
    upx=False,
    codesign_identity=SIGN_IDENTITY,
    entitlements_file=ENTITLEMENTS,
)
coll = COLLECT(exe, a.binaries, a.datas, name=APP_NAME, strip=STRIP, upx=False)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name=f"{APP_NAME}.app",
        icon=icon,
        bundle_identifier="de.robinweniger.myna",
        version=VERSION,
        info_plist={
            "CFBundleDisplayName": APP_NAME,
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "NSHumanReadableCopyright": "© Robin Weniger, Digitale Weiterbildungen",
            "NSHighResolutionCapable": True,
            "LSMinimumSystemVersion": "12.0",
            "NSMicrophoneUsageDescription":
                "Myna nimmt über das Mikrofon Besprechungen auf, um sie lokal zu transkribieren.",
            "NSScreenCaptureUsageDescription":
                "Myna nimmt den Computer-Ton (z. B. Online-Meetings) auf, um ihn lokal zu transkribieren.",
            "NSAudioCaptureUsageDescription":
                "Myna nimmt den Computer-Ton (z. B. Online-Meetings) auf, um ihn lokal zu transkribieren.",
            "CFBundleDocumentTypes": [{
                "CFBundleTypeName": "Audio/Video",
                "CFBundleTypeRole": "Viewer",
                "LSItemContentTypes": ["public.audio", "public.movie"],
            }],
        },
    )
