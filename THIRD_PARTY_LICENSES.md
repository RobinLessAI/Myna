# Myna – verwendete Open-Source-Komponenten

| Komponente | Zweck | Lizenz |
|---|---|---|
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | Transkription | MIT |
| [CTranslate2](https://github.com/OpenNMT/CTranslate2) | Laufzeit für Whisper | MIT |
| [OpenAI Whisper](https://github.com/openai/whisper) Modelle | Spracherkennung | MIT |
| [Silero VAD](https://github.com/snakers4/silero-vad) | Erkennung von Sprachpausen | MIT |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) / [llama-cpp-python](https://github.com/abetlen/llama-cpp-python) | Laufzeit für Sprachmodelle | MIT |
| [Qwen3](https://huggingface.co/Qwen) Sprachmodelle | Zusammenfassung | Apache 2.0 |
| [Qt for Python / PySide6](https://www.qt.io/qt-for-python) | Oberfläche | LGPL v3 |
| [PyAV](https://github.com/PyAV-Org/PyAV) / FFmpeg | Audio-/Video-Dekodierung | BSD-3 / LGPL v2.1+ |
| [ONNX Runtime](https://github.com/microsoft/onnxruntime) | Laufzeit für Silero VAD | MIT |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) | Laufzeit für die Sprechererkennung | Apache 2.0 |
| [WeSpeaker](https://github.com/wenet-e2e/wespeaker) ResNet34-Modell (trainiert auf [VoxCeleb](https://www.robots.ox.ac.uk/~vgg/data/voxceleb/)) | Sprechererkennung (Stimmabdrücke) | Code: Apache 2.0, Modell: CC BY 4.0 |
| [python-docx](https://github.com/python-openxml/python-docx) | Word-Export | MIT |
| [SoundCard](https://github.com/bastibe/SoundCard) | Audioaufnahme (Mikrofon, Computer-Ton) | BSD-3 |
| [LiveKit Python SDK](https://github.com/livekit/python-sdks) mit [WebRTC](https://webrtc.org) Audio Processing | Echo-Unterdrückung | Apache 2.0 / BSD-3 |
| [NumPy](https://numpy.org) | Audio-Verarbeitung | BSD-3 |
| [psutil](https://github.com/giampaolo/psutil) | Hardware-Erkennung | BSD-3 |
| [platformdirs](https://github.com/platformdirs/platformdirs) | Ordnerpfade | MIT |
| [Requests](https://github.com/psf/requests) | Modell-Download | Apache 2.0 |

Die KI-Modelle werden nicht mit dem Programm ausgeliefert. Jeder Nutzer lädt sie beim
ersten Start selbst von huggingface.co herunter.

Qt (LGPL) und FFmpeg (LGPL) sind als separate, austauschbare Bibliotheken
(dynamisch gelinkt) im Programmordner enthalten. Damit sind die Bedingungen der LGPL erfüllt.
