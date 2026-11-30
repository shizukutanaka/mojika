# Mojika — local transcription desktop app

> Product name: **Mojika** (decided 2026-11-30; internal codename/package name remains `moji`). The display name lives in `moji/constants.py` (`APP_NAME`).

## English

Mojika is a Windows-first desktop application that transcribes audio/video files locally on the user's device. It is **free, full-featured, and unlimited**. There are no accounts, no telemetry, no cloud transcription, and no feature locks.

The only payment path is an optional pay-what-you-want button shown on the success screen after transcription. That button is hidden unless a safe HTTPS `store_url` is configured. It only opens the configured store page in the OS browser.

### v1 features

- Input: mp3, wav, m4a, mp4, mov, webm
- Local conversion to mono 16 kHz WAV through ffmpeg
- Local faster-whisper inference using the small model with `compute_type="int8"`
- TXT, SRT, and VTT output files
- Result display and copy button
- English/Japanese UI switching
- Progress display and cooperative cancellation
- Success-screen-only local price comparison: Rev-style cloud transcription benchmark at $0.25/minute, displayed in USD and JPY
- Optional HTTPS store button only when `store_url` is set

Intentionally out of scope for v1: speaker diarization, microphone recording, dictionary registration, text editing, cloud integration, accounts, analytics/telemetry, and external API calls.

### Privacy and networking posture

The application source does not implement network client calls. At runtime it expects a local model directory. The single permitted external action is opening the configured HTTPS store URL in the user's browser when the user clicks the optional support button.

Network access is needed only during development/packaging to install dependencies and download the model. The packaged application is intended to run offline.

### Development setup

Requirements: Python 3.10+ and ffmpeg/ffprobe on PATH.

```bash
python3 -m venv .venv
# Linux/macOS: .venv/bin/python
# Windows: .venv\Scripts\python.exe
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest
```

Run the GUI from source:

```bash
.venv/bin/python -m moji
```

Run the local verification CLI:

```bash
.venv/bin/python -m moji.cli samples/sample-speech.wav --output-dir samples
```

The repository includes a tiny generated speech sample at `samples/sample-speech.wav` for smoke testing. A similar sample can be regenerated where ffmpeg has the `flite` filter:

```bash
ffmpeg -f lavfi -i "flite=text='Hello. This is a local transcription test.':voice=slt" -t 6 samples/sample-speech.wav
```

### Model download (packaging-time only)

The app does not download the model at runtime. Download the faster-whisper small CTranslate2 model before running or packaging:

```bash
# Linux/macOS
.venv/bin/hf download Systran/faster-whisper-small --local-dir models/faster-whisper-small

# Windows
.venv\Scripts\hf.exe download Systran/faster-whisper-small --local-dir models\faster-whisper-small
```

Inference uses `compute_type="int8"` in `moji/transcriber.py`. Before packaging, remove Hugging Face cache metadata inside the model directory if present (`.cache`), leaving files such as `model.bin`, `config.json`, tokenizer, and vocabulary files.

### Windows onedir build procedure

PyInstaller does not cross-compile Windows executables from Linux. Run these steps on Windows.

1. Install Python 3.10+.
2. Create a venv and install dependencies:

   ```powershell
   python -m venv .venv
   .venv\Scripts\python.exe -m pip install -r requirements-dev.txt
   ```

3. Download the model as shown above.
4. Obtain an **LGPL-configured** Windows ffmpeg build. Place `ffmpeg.exe` and `ffprobe.exe` in `bin\`. Include the ffmpeg license/notice files in the final folder.
5. Configure payment if the store is ready. Edit `moji_config.json`:

   ```json
   {"store_url": "https://example-store.invalid/product"}
   ```

   Leave it as an empty string to hide the payment button.
6. Build the folder-format application:

   ```powershell
   .venv\Scripts\pyinstaller.exe --noconfirm --clean --onedir --windowed --name Mojika `
     --collect-all customtkinter `
     --collect-all tkinterdnd2 `
     --collect-all faster_whisper `
     --add-data "models/faster-whisper-small;models/faster-whisper-small" `
     --add-data "moji_config.json;." `
     --add-binary "bin/ffmpeg.exe;bin" `
     --add-binary "bin/ffprobe.exe;bin" `
     run_moji.py
   ```

7. Test `dist\Mojika\Mojika.exe` with a short file first, then one long file.
8. Zip the complete `dist\Mojika` folder for distribution. Do not distribute only the exe; the folder contains required libraries, model, ffmpeg, and configuration.

Expected size depends on the exact dependency and ffmpeg builds. Check the final folder size before release; the product target is under 1 GB.

### Project layout

- `moji/app.py` — customtkinter desktop UI, worker thread, cancellation, success/payment panel
- `moji/transcriber.py` — local faster-whisper wrapper
- `moji/media.py` — input validation and fixed-argument ffmpeg/ffprobe calls
- `moji/formats.py` — pure TXT/SRT/VTT generation
- `moji/pricing.py` — pure local cloud-price conversion
- `moji/i18n.py` — dictionary-backed English/Japanese strings
- `moji/pipeline.py` — end-to-end conversion, transcription, and output writing
- `tests/` — unit tests for subtitles, pricing, i18n, config/payment visibility, validation, outputs, and absence of network client code

### License

Application code: MIT (`LICENSE`). Bundled/dependency licenses: see `THIRD_PARTY_LICENSES.md` and include exact upstream license texts in release packages.

---

## 日本語

Mojika は音声・動画ファイルを利用者の端末内だけで文字起こしする Windows 先行デスクトップアプリです。**完全無料・全機能・回数制限なし**です。アカウント、テレメトリ、クラウド文字起こし、機能制限はありません。

支払い導線は文字起こし完了の成功画面にだけ出る任意額ボタンです。安全な HTTPS の `store_url` が設定されていない場合は非表示です。ボタンは設定済みストアページを OS のブラウザで開くだけです。

### v1 の機能

- 入力: mp3 / wav / m4a / mp4 / mov / webm
- ffmpeg による mono 16 kHz WAV へのローカル変換
- faster-whisper small を `compute_type="int8"` でローカル実行
- TXT / SRT / VTT の保存
- 結果表示とコピー
- 英語・日本語 UI 切替
- 進捗表示とキャンセル
- 成功画面だけで、Rev 相当のクラウド分単位課金（1分 $0.25）を端末内で USD/JPY に換算表示
- `store_url` 設定時だけ任意払いボタンを表示

v1 で入れないもの: 話者分離、マイク録音、辞書登録、テキスト編集、クラウド連携、アカウント、分析/テレメトリ、外部 API 呼び出し。

### 通信方針

アプリ本体のソースにはネットワーククライアント呼び出しを実装していません。実行時はローカルのモデルディレクトリを使います。唯一の外部動作は、利用者が成功画面の応援ボタンを押した時に HTTPS のストア URL をブラウザで開くことです。

ネットワークが必要なのは、開発・パッケージング時の依存取得とモデル取得だけです。配布済みアプリはオフライン動作を前提にします。

### 開発

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest
.venv/bin/python -m moji
```

CLI 実走確認:

```bash
.venv/bin/python -m moji.cli samples/sample-speech.wav --output-dir samples
```

### モデル取得（パッケージング時のみ）

```bash
.venv/bin/hf download Systran/faster-whisper-small --local-dir models/faster-whisper-small
```

Windows では `.venv\Scripts\hf.exe` を使います。アプリは実行時にモデルをダウンロードしません。パッケージ前にモデルフォルダ内の `.cache` があれば除き、`model.bin`・`config.json`・tokenizer 等を同梱してください。

### Windows ビルド概要

詳細なコマンドは上部の英語手順と同じです。Windows 上で依存導入、モデル取得、LGPL 構成の `ffmpeg.exe` / `ffprobe.exe` を `bin\` に配置し、PyInstaller onedir で `dist\Mojika` を作ります。`moji_config.json` の `store_url` が空なら支払いボタンは出ません。フォルダ全体を配布し、exe 単体では配布しません。

ライセンス: 本体 MIT。同梱物は `THIRD_PARTY_LICENSES.md` を参照し、リリース時には正確な upstream ライセンス本文を同梱してください。
