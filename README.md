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
- Word timestamps captured during transcription, enabling subtitle cue splitting at word boundaries
- Readable SRT/VTT subtitles: when usable word timings exist, long cues are split on word boundaries using readability limits of 7 seconds per cue, 2 lines per cue, and per-language line lengths (42 characters for most languages, 16 for Japanese/Chinese/Korean)
- Advisory likely-not-speech flags from engine confidence signals, intended to surface possible hallucinations; the flag never removes text, and VTT files include a NOTE comment identifying flagged cue ranges
- Result display and copy button
- 95-language UI switching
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

The model ships as a separate download from the app (see the build procedure below), so app updates do not force users to re-download it. For packaging, the downloaded float16 weights are converted to int8 storage with `scripts/quantize_model.py` (the build script runs it automatically), which roughly halves the model size; the runtime configuration and tokenizer files are carried over unchanged. Users place the model package's `models` folder next to the app executable; if no model is found, the app says where it is expected instead of failing silently.

### Advanced transcription setting

faster-whisper voice activity detection (VAD) is enabled by default. To diagnose edge clipping, it can be disabled in `moji_config.json`:

```json
{"store_url": "", "vad_filter": false}
```

Restart the app after editing the file. Omit the key, or set it to `true`, to keep the default behavior. The verification CLI also accepts `--no-vad-filter` for one-off comparisons.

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
   {"store_url": "https://<your-store-host>/product"}
   ```

   Leave it as an empty string to hide the payment button.
6. Build the folder-format application:

   ```powershell
   .venv\Scripts\pyinstaller.exe --noconfirm --clean --onedir --windowed --name Mojika `
     --collect-all customtkinter `
     --collect-all tkinterdnd2 `
     --collect-all faster_whisper `
     --add-data "moji_config.json;." `
     --add-binary "bin/ffmpeg.exe;bin" `
     --add-binary "bin/ffprobe.exe;bin" `
     run_moji.py
   ```

   The model is not bundled into the app folder. `scripts/build-windows.bat` performs this whole procedure and additionally converts and packages the model; prefer it over running these steps by hand.

7. Test `dist\Mojika\Mojika.exe` with a short file first, then one long file. For the test, place the converted model's `models` folder next to the exe (see step 8).
8. Distribute two zips:
   - `Mojika-Windows.zip` — the complete `dist\Mojika` folder (libraries, ffmpeg, configuration; no model). Do not distribute only the exe.
   - `Mojika-Model.zip` — a `models` folder holding the int8-converted `faster-whisper-small` directory, produced by `scripts\quantize_model.py` from the downloaded model. Users unzip it into the Mojika folder so that `models` sits next to `Mojika.exe`, and only need it again when the model itself changes.

Expected size depends on the exact dependency and ffmpeg builds. Check the final folder size before release; the product target is under 1 GB.

### Project layout

- `moji/__main__.py` — `python -m moji` entry point for the desktop app
- `moji/app.py` — customtkinter desktop UI, worker thread, cancellation, file queue, success/payment panel
- `moji/cli.py` — command-line verification runner
- `moji/config.py` — local configuration load/save and validation for the store URL, UI language, and VAD setting
- `moji/constants.py` — product, model, language, subtitle, confidence-flag, and pricing constants
- `moji/formats.py` — pure TXT/SRT/VTT generation, subtitle cue splitting, and confidence-flag rendering
- `moji/i18n.py` — dictionary-backed strings for 95 languages
- `moji/media.py` — input validation and fixed-argument ffmpeg/ffprobe calls
- `moji/paths.py` — runtime path resolution for source checkouts and PyInstaller builds
- `moji/pipeline.py` — end-to-end conversion, transcription, and output writing
- `moji/pricing.py` — pure local cloud-price conversion
- `moji/transcriber.py` — local faster-whisper wrapper, model discovery, word timings, and cancellation
- `tests/` — unit tests for subtitles, pricing, i18n, config/payment visibility, validation, outputs, GUI behavior, CLI, evaluation helpers, feature-map drift, and absence of network client code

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
- 文字起こし時に単語タイムスタンプを保持し、字幕キューを単語境界で分割可能にする
- SRT/VTT の読みやすさ規則: 利用可能な単語タイムスタンプがある場合、7秒・2行・1行42字（日本語・中国語・韓国語は16字）の読みやすさ上限を使い、長いキューを単語境界で分割
- エンジン信頼度にもとづく「音声でない可能性」フラグ（幻覚の注意情報）。フラグで本文は削除せず、VTT では対象キュー範囲を示す NOTE コメントを記録
- 結果表示とコピー
- 95言語 UI 切替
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

Windows では `.venv\Scripts\hf.exe` を使います。アプリは実行時にモデルをダウンロードしません。モデルは本体とは別に配布します: パッケージ時に `scripts/quantize_model.py` で int8 保存形式へ変換し（ビルドスクリプトが自動実行）、`models` フォルダとして単体の ZIP にします。利用者はその `models` フォルダをアプリの隣に置きます。

高度な文字起こし設定: faster-whisper の VAD は既定で有効です。文頭・文末の切り落としを調べる場合だけ、`moji_config.json` で `"vad_filter": false` を指定できます。編集後はアプリを再起動してください。キーを省略するか `true` にすると既定挙動です。検証 CLI では `--no-vad-filter` でも切り替えられます。

### Windows ビルド概要

詳細なコマンドは上部の英語手順と同じです。Windows 上で依存導入、モデル取得、LGPL 構成の `ffmpeg.exe` / `ffprobe.exe` を `bin\` に配置し、PyInstaller onedir で `dist\Mojika` を作ります。`moji_config.json` の `store_url` が空なら支払いボタンは出ません。本体フォルダ全体を配布し、exe 単体では配布しません。モデルは int8 変換したものを別 ZIP で配布し、利用者が `models` フォルダをアプリの隣に置く形です。

ライセンス: 本体 MIT。同梱物は `THIRD_PARTY_LICENSES.md` を参照し、リリース時には正確な upstream ライセンス本文を同梱してください。
