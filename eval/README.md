# Mojika evaluation set

A small, fixed evaluation set that measures the shipped transcription
engine (faster-whisper `small`, via `moji.transcriber.Transcriber` with the
production settings: beam_size=5, vad_filter=True, automatic language
detection) against synthetic speech fixtures with known reference text.

This is a regression harness, not a benchmark: the fixtures are synthetic
speech, so the numbers bound what can be claimed about real human speech
(see "Limitations").

## Cases

Defined in `cases.json`:

| id | kind | language | what it checks |
|---|---|---|---|
| en-accuracy | accuracy | en | Character error rate (CER) on 3 short sentences |
| ja-accuracy | accuracy | ja | Same yardstick as en-accuracy (report-only, see below) |
| en-boundary | boundary | en | 12 keyword sentences over ~49 s (crosses Whisper's internal ~30 s window), with no added leading or trailing padding around the first/last sentence: no dropped sentences — including VAD edge clipping at either end — no repeated sentences, sane output length |
| ja-boundary | boundary | ja | Same design as en-boundary over ~68 s (report-only, see below) |
| en-silence | nonspeech | en | 20 s of pure silence: any text produced is invented, so every text segment must carry the likely-not-speech flag |
| en-music | nonspeech | en | 24 s of pure musical tones: same check as en-silence (music is the classic hallucination trigger) |

Mojika hands the whole file to faster-whisper in one call, so the "chunk
boundaries" these cases guard are Whisper's internal windowing boundaries:
the places where repetition loops and dropped sentences would appear in
long-form transcription.

## Scoring (same yardstick for every language)

Implemented in `metrics.py` (unit-tested by `tests/test_eval_metrics.py`):

* Text is normalized — NFKC, case folded, katakana folded to hiragana,
  punctuation and whitespace removed — then scored with CER. Accuracy
  reports also carry token-based WER; Japanese tokens use the fixed
  `janome==0.5.2` convention documented in `RTF-WER-PROCEDURE.md`.
* Boundary cases additionally check each sentence's unique keyword
  ("marker"): never appearing = suspected drop, appearing more than once
  = suspected repetition, plus the output/reference length ratio as a
  loop-inflation guard.
* Nonspeech cases contain no speech at all, so there is no reference
  text to score against. The check is on the flag, not the text: every
  segment the engine returns must be flagged `likely_not_speech`
  (no_speech_prob ≥ 0.6 or avg_logprob ≤ −1.0 — the bounds Whisper's own
  reference decoding uses). Flagged text is kept, never deleted; the
  failure being guarded is invented text presented *without* the flag.
  The fixtures are language-neutral (silence / pure tones) and are filed
  under English because that is the environment the thresholds are
  verified in; Japanese flag behaviour stays report-only, like the
  other Japanese cases, and the flags themselves are advisory in every
  language.
* Thresholds live in `cases.json`. They are regression guards set from the
  measured baseline, not quality claims.

## Running

```bash
.venv/bin/python eval/run_eval.py            # all cases
.venv/bin/python eval/run_eval.py --only en-boundary
```

Exit code is 0 when every non-report-only case is within its thresholds.
A JSON report is written to `eval/last-report.json`. A full run takes a
few minutes on an idle machine (longer under load); the model is loaded
once for all cases.

## Measuring speed knobs

`run_eval.py` remains the fixed production-settings regression harness. When
measuring a speed-related knob (quantization/model storage, compute type,
beam width, VAD, CPU threading, or worker count), use
`measure_rtf_wer.py` and follow `RTF-WER-PROCEDURE.md`. The required record
is paired: the Japanese accuracy RTF and Japanese WER over the same audio
in the same row, with overall RTF, CER, and case-level detail in the JSONL
artifact. The current Japanese fixtures stay report-only; the procedure does
not turn them into a real-speech quality claim.

Fixtures are committed WAV files (16 kHz mono). Regenerating them needs
ffmpeg (English, via the `flite` filter — the same style as
`samples/sample-speech.wav`) and espeak-ng (Japanese). The nonspeech
fixtures (silence / tones) are generated with the Python standard
library only and need neither:

```bash
.venv/bin/python eval/generate_fixtures.py
```

## Latest measured results (2026-12-12, this repository's environment)

These historical results predate the paired RTF/WER measurement procedure.
They remain regression-baseline evidence, not speed-knob adoption records.

Measured with word timestamps and per-segment confidence capture enabled
(the settings the cue-splitting and hallucination-flag features ship
with):

| case | result | detail |
|---|---|---|
| en-accuracy | PASS | CER 0.037, detected en (p=1.00) — unchanged from the 2026-12-10 baseline |
| en-boundary | PASS | missing=[], repeated=[], length ratio 0.93, detected en (p=0.99) |
| en-silence | PASS | 0 text segments over 20 s of silence |
| en-music | PASS | 1 invented segment ("Oh", 0.0–0.28 s) over 24 s of tones, and it was flagged likely-not-speech, so unflagged = 0 |
| ja-accuracy | report-only | CER 2.28–2.65 across two runs, language detected as "la" (p=0.25); hypothesis was a hallucinated symbol loop whose length varies between runs |
| ja-boundary | report-only | 10 of 12 markers missing, length ratio 0.11; only fragments of the last few sentences were recovered |

One en-boundary run in this session reported missing=[7] (the "harbor"
sentence). The sentence was not dropped: the engine had spelled the
keyword "Harbour" and written the number out ("Eight"), and the marker
list only carried the US spelling. "harbour" was added as a surface
variant of the marker — the same convention the Japanese cases use for
kana/kanji variants — and re-checking that run's hypothesis offline
gives missing=[], repeated=[], length ratio 0.96. A sentence that is
actually dropped still fails, because neither spelling appears.

The English boundary case — the regression this set was built to guard —
shows no repetition and no drop across the window boundary with the
current engine settings.

## Limitations

* **The Japanese numbers measure the synthesizer, not the engine.**
  espeak-ng-data ships Japanese only as mbrola voices (mb-jp1/2/3). The
  mbrola diphone data is not present in this environment, and the mbrola
  binary itself is a 32-bit executable that the sandbox's seccomp filter
  kills (verified 2026-12-10), so the Japanese fixtures were synthesized
  through espeak-ng's degraded fallback. That audio is not intelligible
  to the engine: language detection fails and most content is dropped or
  hallucinated. Japanese cases are therefore `report_only` in
  `cases.json` — measured and printed, never failing the run.
* **Real human speech is unverified.** No recorded-voice fixture exists
  yet. The first real Japanese (and English) voice recordings added as
  fixtures should get hard thresholds set from their first measurement,
  and the synthetic Japanese cases should then be retired or kept as
  stress cases.
* A side observation from the Japanese runs: on audio the engine cannot
  recognize as speech at all, the output can collapse to near-nothing
  (length ratio 0.11) or to a hallucinated symbol loop. This is recorded
  as an observation about unintelligible input only; it is not evidence
  about real speech, and no product behavior was changed on its basis.
