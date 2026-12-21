# PyInstaller-Bauanleitung für Windows, macOS (Apple-Chip und Intel) und Linux.
# Aufruf aus dem Projektordner:  pyinstaller packaging/myna.spec --noconfirm
import os
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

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
for pkg in ("faster_whisper", "ctranslate2", "llama_cpp", "av", "onnxruntime", "sherpa_onnx", "tokenizers",
            "docx", "soundcard", "livekit"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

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
              "PySide6.QtDataVisualization", "PySide6.QtPdf"],
    noarchive=False,
)
pyz = PYZ(a.pure)

# PyInstaller wandelt PNG mit Pillow in .ico/.icns um. Der Mac bekommt eine eigene Fassung
# nach Apples Raster (Kachel mit Rand und Schatten), sonst wirkt das Symbol im Dock zu groß.
icon = str(ROOT / "packaging" / ("icon_mac.png" if sys.platform == "darwin" else "icon.png"))

exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name=APP_NAME,
    console=False,
    icon=icon,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name=APP_NAME, upx=False)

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
