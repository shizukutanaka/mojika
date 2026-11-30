# Third-party components and licenses

Mojika itself is distributed under the MIT License (see `LICENSE`).

Core bundled/dependent components:

| Component | License | Notes |
| --- | --- | --- |
| OpenAI Whisper model weights (`Systran/faster-whisper-small` conversion) | MIT | Model card and license are included in the downloaded model directory. |
| faster-whisper | MIT | Local inference front end. |
| CTranslate2 | MIT | Local inference runtime. |
| ffmpeg / ffprobe | LGPL or GPL depending on the selected binary build | Package only an LGPL-configured Windows build for v1, and include that build's license text and attribution. Do not use a GPL/nonfree build unless licensing is reassessed. |
| customtkinter | CC0-1.0 | Desktop UI widgets. |
| tkinterdnd2 | MIT | Optional drag-and-drop integration. |
| PyAV | BSD-3-Clause | Audio decoding support used by faster-whisper. |
| ONNX Runtime | MIT | VAD/runtime dependency. |
| tokenizers | Apache-2.0 | Tokenization dependency. |
| huggingface-hub / requests | Apache-2.0 | Build-time/dependency libraries; the application is designed to run from local model files. |
| NumPy | BSD-3-Clause and bundled-component licenses | Numeric runtime dependency. |

Before release, generate a complete license inventory from the exact build environment and bundle the license texts with the application. This file is the required attribution starting point, not a substitute for the exact upstream license files.
