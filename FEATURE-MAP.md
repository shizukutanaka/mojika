# Mojika 機能地図（FEATURE-MAP）

Mojika の全機能・到達方法・識別子を、現行コードの実測で記録した地図。
曖昧な報告（「保存できない」「ボタンが出ない」等）を、この地図の識別子で
再現可能な形に直すためのもの。

- 対象: `moji.constants.APP_NAME` = Mojika、`moji.constants.APP_VERSION` = 0.1.0
- 実測日: 2026-12-10（main 6612136 + feature/mojika-feature-map）
- 検査: この地図の引用は `tests/test_feature_map.py` が実在を固定する。
  地図を直したらテストも通すこと。テストが落ちたら、地図か実装のどちらかが
  古い。

## 引用の規約（ドリフト検査の対象）

- バッククォートで囲んだリポジトリ内パス（例: `moji/app.py`）は実在する
  ファイル／フォルダでなければならない。
- `moji.pipeline.transcribe_media_file` のようなドット区切りの識別子は、
  インポートして属性を辿れる実在のものでなければならない。
- `AppConfig.store_url` は設定データクラスのフィールド、`MojiApp.open_button`
  は GUI クラスの属性／メソッドとして実在しなければならない。
- `--model-path` のような引用は検証用 CLI の引数として実在しなければならない。
- `t("app_title")` のような引用は UI 文言キーとして英語辞書に実在しなければ
  ならない。
- 配布物の中のファイル（Mojika.exe や同梱の ffmpeg.exe 等、リポジトリ外の
  もの）はバッククォートなしで書く。

## 1. 起動入口

| 入口 | 識別子 | 備考 |
|---|---|---|
| GUI（ソース実行） | `moji/__main__.py` → `moji.app.main` | python -m moji で起動 |
| GUI（スクリプト） | `run_moji.py` → `moji.app.main` | PyInstaller の entry もこれ |
| GUI（配布物） | Mojika.exe（リポジトリ外） | onedir フォルダごと配布する |
| 検証用 CLI | `moji/cli.py` の `moji.cli.main` | python -m moji.cli で起動。下記 §2 |
| 評価ハーネス | `eval/run_eval.py` | 開発用。下記 §8 |

起動引数: GUI の第1引数にメディアファイルのパスを渡すと、起動直後にその
ファイルの文字起こしを自動で始める（エクスプローラから exe へファイルを
ドロップする操作や、右クリックの「プログラムから開く」に相当）。
不正なパスは通常のファイル選択時と同じ検証・エラー表示を通る。

## 2. 検証用 CLI（`moji.cli.build_parser`）

- 位置引数: input（音声・動画ファイル）
- オプション: `--model-path`（モデルフォルダの上書き）、`--output-dir`
  （出力先フォルダの上書き）、`--vad-filter` / `--no-vad-filter`
  （VAD の明示指定。既定は有効）、`--vad-threshold`
  （VAD の音声判定閾値 0.0〜1.0。未指定ならエンジン既定のまま）
- 終了コード: 0 = 成功、1 = エラー、130 = キャンセル
- 出力: 検出言語と、生成した txt / srt / vtt のパスを標準出力へ

## 3. GUI 画面要素（`moji/app.py` の MojiApp）

到達方法はすべて起動直後の画面から追加操作なしで届く。

| 要素 | 識別子 | 役割・到達方法 |
|---|---|---|
| アプリ名表示 | `MojiApp.title_label` | 文言は `t("app_title")` |
| 言語ラベル | `MojiApp.language_label` | 文言は `t("language")` |
| 言語メニュー | `MojiApp.language_menu` | 表示名の一覧から選択。即時切替し、選択を `MojiApp._on_language_change` が設定へ保存する |
| ドロップ枠 | `MojiApp.drop_frame` | ファイルのドラッグ&ドロップ受け口（ルートウィンドウも登録） |
| ドロップ見出し | `MojiApp.drop_label` | 文言は `t("drop_prompt")` |
| 対応形式表示 | `MojiApp.drop_subtitle` | 文言は `t("drop_subtitle")` |
| ファイルを開くボタン | `MojiApp.open_button` | 押すと `MojiApp._choose_file` がファイルダイアログを開く |
| ドロップ処理 | `MojiApp._on_drop` | 先頭の1ファイルだけを受ける |
| 開始処理 | `MojiApp._start_file` | 検証 → 進捗表示 → ワーカースレッド `MojiApp._run_transcription`。処理中（モデル読み込み中を含む）に来たファイルは捨てず `MojiApp.pending_files` に積み、現在の処理が終わり次第 `MojiApp._begin_transcription` で順に開始する |
| 進捗ラベル | `MojiApp.progress_label` | 段階名と `t("progress_percent")` を表示 |
| 進捗バー | `MojiApp.progress` | 0.0〜1.0 |
| キャンセルボタン | `MojiApp.cancel_button` | 実行中だけ有効。`MojiApp._cancel` が協調キャンセルを立てる |
| 結果テキスト | `MojiApp.textbox` | 成功時に文字起こし結果を表示 |
| コピーボタン | `MojiApp.copy_button` | 結果がある時だけ有効。`MojiApp._copy_text` |
| 成功パネル | `MojiApp.success_frame` | 成功時だけ表示（初期は非表示） |
| 成功見出し | `MojiApp.success_title` | 文言は `t("success_title")` |
| 成功詳細 | `MojiApp.success_detail` | 文言は `t("success_detail")`（保存先の説明） |
| 価格比較ラベル | `MojiApp.cost_label` | 文言は `t("cloud_value")`。成功画面だけ |
| 応援文ラベル | `MojiApp.support_label` | 文言は `t("support_prompt")` |
| 応援ボタン | `MojiApp.pay_button` | `MojiApp._open_store`。store_url が有効な HTTPS の時だけ表示 |
| 状態ラベル | `MojiApp.status_label` | 待機時は `t("ready")`、実行中は `t("transcribing")`、エラー時は `t("error")` |

- 成功時の後処理は `MojiApp._on_success`、キャンセル時は
  `MojiApp._on_cancelled`、エラー時は `MojiApp._on_error`。
  いずれも最後に `MojiApp._start_next_pending` がキューの先頭を開始する。
- キーボードショートカット: なし（実測: bind の登録はコードに無い）。
- 文言キーは全95言語で同一キー集合（`moji.i18n.TRANSLATIONS`、英語は22キー）。

## 4. 処理パイプライン（`moji/pipeline.py`）

入口は `moji.pipeline.transcribe_media_file`。段階は次の順で進む。

1. 入力検証: `moji.media.validate_input_file`
   - 実在する通常ファイルで、拡張子が `.mp3` `.wav` `.m4a` `.mp4` `.mov`
     `.webm` のいずれか（`moji.constants.SUPPORTED_EXTENSIONS`）、
     サイズが 0 より大きいこと。
   - 失敗は `moji.media.MediaError`（キーは missing_file / invalid_file）。
2. 音声変換: `moji.media.convert_to_wav16k`
   - ffmpeg で mono 16 kHz WAV へ変換。段階名は converting
     （文言は `t("converting")`）。
   - キャンセルされると `moji.media.ConversionCancelled`。
3. 文字起こし: `moji.transcriber.Transcriber` の `moji.transcriber.Transcriber.transcribe`
   - faster-whisper をローカル実行。モデルは small
     （`moji.constants.MODEL_SIZE`）、計算形式は int8
     （`moji.constants.MODEL_COMPUTE_TYPE`）。beam_size は 5。vad_filter は
     既定で有効だが、GUI では `AppConfig.vad_filter`、CLI では
     `--no-vad-filter` で切り替えられる。VAD の閾値は
     `AppConfig.vad_threshold` / CLI の `--vad-threshold` で指定でき、
     指定時のみ `vad_parameters` としてエンジンへ渡る（未指定時は
     エンジン既定のまま）。単語タイムスタンプも有効で、
     各セグメントは
     `moji.formats.WordTiming` の列として保持される。
   - 各セグメントはエンジンの信頼度（no_speech_prob / avg_logprob）も
     保持し、`moji.formats.TranscriptSegment.likely_not_speech` が閾値
     （`moji.constants.NO_SPEECH_PROB_THRESHOLD` /
     `moji.constants.AVG_LOGPROB_THRESHOLD`）で「音声でない可能性が高い」
     区間を判定する。印は助言のみで、本文はどの出力からも消えない。
   - 段階名は transcribing（文言は `t("transcribing")`）。進捗は全体の
     0.02〜1.0 へ写像される。
   - キャンセルされると `moji.transcriber.TranscriptionCancelled`。
4. 出力書き出し: `moji.pipeline.write_outputs`
   - 形式は `moji.formats.segments_to_txt`、`moji.formats.segments_to_srt`、
     `moji.formats.segments_to_vtt` の3種。
   - 字幕（SRT / VTT）は `moji.formats.split_segment_cues` が単語境界で
     キューを分割し、読みやすさ規則として最大 `moji.constants.SUBTITLE_MAX_LINES` 行、
     最長 `moji.constants.SUBTITLE_MAX_CUE_SECONDS` 秒、最短
     `moji.constants.SUBTITLE_MIN_CUE_SECONDS` 秒を適用する。1行の最大字数は
     `moji.constants.SUBTITLE_DEFAULT_MAX_LINE_CHARS` を基準に、日本語・中国語・
     韓国語では `moji.constants.SUBTITLE_MAX_LINE_CHARS_BY_LANGUAGE` の値へ切り替わる
     （`moji.pipeline.write_outputs` が検出言語を字幕レンダラーへ渡す）。句読点の直後は
     行分割位置として優先される。単語情報が無いセグメント、または時刻付き単語を
     連結してもセグメント本文を再現できない（一部の単語時刻が欠けている）
     セグメントは、従来どおりセグメント単位のキューになる。全文（TXT）は分割しない。
   - VTT では印の付いたキューの範囲が NOTE コメントに列挙される
     （SRT にはコメント形式が無いため載せず、全文にも印を織り込まない）。
   - 出力先は入力ファイルと同じフォルダ（CLI では出力先を変更可能）。
     ファイル名は入力の stem に拡張子 .txt / .srt / .vtt を付けたもの。
   - 既存ファイルは上書きせず、連番サフィックスで別名にする。

## 5. モデルと外部バイナリの探索

- モデル探索: `moji.transcriber.default_model_path`
  - 候補は `moji.transcriber.model_candidates` の順: `moji.paths.runtime_root`
    配下の models/faster-whisper-small、次に（パッケージ実行時）
    `moji.paths.executable_dir` の隣の同パス、最後にカレントフォルダの同パス。
    中に models/faster-whisper-small/model.bin があることが条件。
    配布は本体とモデルを分けており、利用者はモデル側の models フォルダを
    アプリの隣に置く。見つからない場合は置き場所を案内する文面で
    `moji.transcriber.ModelNotFoundError` を出す。
  - 明示指定がある場合は `moji.transcriber.Transcriber` の初期化で検証し、
    無ければ `moji.transcriber.ModelNotFoundError`。
  - 取得元リポジトリ名は `moji.constants.DEFAULT_MODEL_REPO`。
    実行時にダウンロードはしない（取得はパッケージング時だけ）。
- ffmpeg / ffprobe 探索: `moji.media.find_media_binary`
  - 同梱フォルダ（bin 配下、またはバイナリ名フォルダ配下）を先に、
    次に PATH を探す。
- 実行時間の測定: `moji.media.probe_duration`（ffprobe、失敗時は None）。

## 6. 設定（`moji/config.py`、`moji_config.json`）

- 配置: `moji.paths.runtime_root` の直下にある `moji_config.json`。
- 読み込み: `moji.config.load_config_detailed`（結果は
  `moji.config.ConfigLoadResult`）。壊れた設定は既定値へ倒し、エラー文字列を
  状態ラベルへ表示する。
- 保存: `moji.config.save_config`。言語切替時に自動保存される。壊れた既存
  ファイルは一意なバックアップ名へ退避してから書き換える。
- フィールド:
  - `AppConfig.store_url`: 応援ボタンのリンク先。空なら非表示。
    表示条件は `moji.config.payment_button_visible`（HTTPS でユーザー情報
    なしの URL のみ有効）。
  - `AppConfig.language`: UI 言語の保存値。空なら OS から検出
    （`moji.i18n.detect_system_language`）。正規化は
    `moji.i18n.normalize_language`。
  - `AppConfig.vad_filter`: faster-whisper の VAD を使うか。省略 / true
    が既定（有効）。GUI には専用のスイッチを出さず、JSON で false を
    指定した場合だけ無効化する。言語切替で設定を保存してもこの値を
    保持する。
  - `AppConfig.vad_threshold`: VAD の音声判定閾値（0.0〜1.0）。省略時は
    None で、エンジン既定のまま（`vad_parameters` 自体を渡さない）。
    数値でない値や範囲外の値は読み込みエラーとして報告され、None に
    落ちる。言語切替で設定を保存してもこの値を保持する。
- 言語の正本: `moji.constants.SUPPORTED_LANGUAGES`（全95言語）と
  `moji.i18n.LANGUAGE_NAMES`（表示名）。既定は `moji.constants.DEFAULT_LANGUAGE`。

## 7. 価格比較表示（`moji/pricing.py`）

- 計算: `moji.pricing.cloud_equivalent_cost`、表示整形:
  `moji.pricing.format_cost_usd_jpy`。
- 単価は `moji.constants.CLOUD_RATE_USD_PER_MINUTE`（$0.25/分、Rev 相当の
  基準）、換算レートは `moji.constants.USD_JPY_RATE`（150）。
- 表示は成功画面だけ。端末内で計算し、通信はしない。

## 8. 評価ハーネス（開発用、`eval/`）

- 実行: `eval/run_eval.py`（引数 --only と --model-path は
  `eval/README.md` が正本）。
- ケース定義: `eval/cases.json`（en/ja accuracy、en/ja boundary、
  en-silence / en-music の6件。日本語の accuracy / boundary は report_only）。
  boundary の合成音声は先頭文の前・末尾文の後に無音を追加していないため、
  VAD による文頭・文末の欠落も missing キーワードで検査する。
- 採点: `eval/metrics.py`（CER、固定規約の WER、境界ケースのキーワード検査）。
- 高速化ノブの測定: `eval/measure_rtf_wer.py`。RTF と日本語 WER を対で
  記録する固定手順は `eval/RTF-WER-PROCEDURE.md`。
- フィクスチャ生成: `eval/generate_fixtures.py`。

## 9. ビルド・配布

- Windows ビルドの入口は `scripts/build-windows.bat`。手順の正本は
  `README.md` の Windows onedir build procedure。
- 配布物は2つに分かれる: 本体（モデルなし）と、モデル単体
  （`scripts/quantize_model.py` で int8 保存形式へ変換した
  models/faster-whisper-small）。アプリ更新時は本体だけを
  再ダウンロードすればよい。
- 同梱ライセンス: `LICENSE` と `THIRD_PARTY_LICENSES.md`。
- 依存定義: `pyproject.toml`、`requirements.txt`、`requirements-dev.txt`。

## 10. 初回成功の手順（2026-12-10 実測）

初回成功 = 最初のファイルを文字起こしし、結果テキストと保存ファイルを得る
こと。実測は同梱サンプル `samples/sample-speech.wav`（約6秒）を使用。

| 経路 | 操作数（起動後） | 実測 |
|---|---|---|
| GUI・ダイアログ | 2（開くボタン → ダイアログで選択・確定） | 選択直後に自動開始し、約22秒で成功画面（モデル読み込み時間を含む） |
| GUI・ドラッグ&ドロップ | 1（ドロップ） | 同上 |
| GUI・引数起動 | 0（起動のみ） | exe へファイルをドロップ／引数にパスを渡すと自動開始。本ブランチで対応（従来は引数が無視され、ダイアログ経路の2操作が追加で必要だった） |
| CLI | 1コマンド | python -m moji.cli にファイルを指定。約21秒で txt / srt / vtt を出力 |

成功時に得られるもの: 結果テキストの画面表示（コピー可能）、入力と同じ
フォルダへの .txt / .srt / .vtt 保存、成功パネルの表示。応援ボタンは
store_url 未設定なら出ない（実測で非表示を確認）。
