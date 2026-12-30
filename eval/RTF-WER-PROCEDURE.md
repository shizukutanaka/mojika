# 高速化ノブ測定手順: RTF と日本語 WER の対記録

この手順は、文字起こしを速くする可能性のあるノブを変えるときに、速度だけを見て採否を決めないための固定手順である。対象は、量子化・モデル保存形式、`compute_type`、ビーム幅、VAD、CPU スレッド数、ワーカー数などである。製品の既定挙動や品質の約束をここで変えるものではない。

## 固定する指標

- **RTF (real-time factor)** = 文字起こし経過時間 ÷ 入力音声時間。小さいほど速い。モデル読み込みと最初のケースによるウォームアップ走は測定値に入れない。
- **日本語 WER** = 形態素分割後の語列に対する編集距離 ÷ 参照語数。日本語は空白区切り言語ではないため、この repo では `janome==0.5.2` の表層形を使う固定規約とする。分割後の各表層形は既存評価と同じく NFKC、case fold、カタカナのひらがな寄せ、句読点・空白除去を行う。
- **CER** も同時に記録する。日本語 WER は分割規約に依存するため、差異の確認用に文字単位 CER を残す。英語 WER は Unicode の語文字列を単位とする。

WER/CER は小さいほど誤りが少ない。表には 2 つの RTF を置く。overall RTF は標準 4 件全体の速度、ja accuracy RTF は日本語 WER と同じ音声での速度である。採否は必ず **ja accuracy RTF と日本語 WER の対** を同じ行で見て、overall RTF を速度の代表値として併記する。英語の数値だけ、速度だけ、または単発メモだけで採用しない。

## 標準ケース

既定では次の 4 件を同じ順で測る。

1. `en-accuracy`
2. `en-boundary`
3. `ja-accuracy`
4. `ja-boundary`

速度は短い accuracy ケースだけでは不安定になりやすいので boundary ケースを含める。無音声ケースは高速化ノブの品質比較の標準対象ではない。

現状の日本語フィクスチャは合成音声で、エンジンにとって十分に理解可能な日本語音声ではないことが分かっている。そのため日本語ケースは従来どおり **report-only** であり、この手順はその方針を変えない。現在の日本語 WER は「同じ合成フィクスチャ上での相対比較」にだけ使い、実人声・実利用の品質主張には使わない。実人声フィクスチャが入ったら、この手順の記録列は変えずにケースを追加・置き換える。

## 実行手順

開発依存を更新しておく。

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
```

まず、比較するマシンと同じ条件で現在の既定値を測る。過去の別環境の baseline を使い回さない。

```bash
.venv/bin/python eval/measure_rtf_wer.py \
  --label baseline \
  --quantization int8_float16 \
  --compute-type int8 \
  --beam-size 5 \
  --vad-filter \
  --cpu-threads 0 \
  --num-workers 1
```

次に、一度に **1 つのノブだけ** を変えて同じコマンドを測り直す。確認順は、別段の理由がなければ baseline → 量子化/モデル保存形式 → ビーム幅 → VAD → CPU 並列度とする。

例: ビーム幅だけを変える場合。

```bash
.venv/bin/python eval/measure_rtf_wer.py \
  --label beam1 \
  --quantization int8_float16 \
  --compute-type int8 \
  --beam-size 1 \
  --vad-filter \
  --cpu-threads 0 \
  --num-workers 1
```

例: VAD だけを止める場合は `--no-vad-filter` にする。VAD の閾値だけを変える場合は `--vad-threshold 0.3` のように指定する（未指定ならエンジン既定のまま。閾値は `configuration` に記録され、未指定は null になる）。量子化を比較する場合は、対象モデルディレクトリを `--model-path` に指定し、実際の保存形式を `--quantization` に書く。特定ケースだけを測る場合は `--case` を繰り返すが、採否に使う正式記録では既定 4 件を使う。

## 記録形式

詳細な機械可読記録は JSON Lines で `eval/measurements/rtf-wer.jsonl` に追記される。1 行が 1 設定の測定で、少なくとも次を保持する。

- `recorded_at` / `label` / `quantization` / `git_commit`
- `environment`（Python、platform、CPU モデル/数、faster-whisper、ctranslate2、av、janome の版）
- `configuration`（model path、model.bin のサイズと SHA-256、compute type、beam size、VAD、VAD threshold（未指定は null）、CPU threads、workers、warmup）
- `aggregate`（総音声時間、総経過時間、overall RTF、日本語/英語 accuracy 部分集合の RTF・WER・CER と素カウント）
- `cases`（ケースごとの RTF、WER、CER、境界ケース指標、検出言語。転写本文は measurement artifact に入れない）

スクリプトは同じ内容の要約を固定列の Markdown 行として出力する。人が読む表には次の列だけを使い、列を増減しない。

```markdown
| recorded_at UTC | label | quantization | compute_type | beam_size | VAD | cpu_threads | num_workers | overall RTF | ja accuracy RTF | ja WER | ja CER | en WER | en CER | cases | artifact |
```

採否の根拠にする測定では、JSONL の該当行または出力された Markdown 行を変更の記録と一緒に残す。探索で捨てた測定まで repo に残す必要はないが、採用・不採用を決めた行は残す。

## 比較の決め方

- baseline と候補は、同じマシン、同じケース、同じ測定スクリプト版で比較する。
- 一度に 2 つ以上のノブを変えた行は、どのノブが効いたか分からないので採否の根拠にしない。
- overall RTF と ja accuracy RTF が下がり、日本語 WER が上がらない場合だけ、速度改善候補になる。
- RTF と日本語 WER がトレードオフの場合は、数値を記録したうえで人が判断する。自動で採用しない。
- 日本語 WER が悪化しているのに英語 CER や速度だけで採用しない。
- 現在の合成日本語フィクスチャでは実利用の品質を主張できないため、製品上の品質約束や README の表現をこの測定だけで変えない。
