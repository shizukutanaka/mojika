"""Generate the evaluation audio fixtures from eval/cases.json.

Fixtures are synthetic speech, following the style of the shipped
samples/sample-speech.wav (which was generated with ffmpeg's flite filter):

* English sentences are synthesized with ffmpeg's `flite` filter (voice slt).
* Japanese sentences are synthesized with espeak-ng (voice ja, fed the kana
  reading stored as `tts_text` in cases.json so the phonemes are correct).

Known limitation (measured 2026-12-10, see eval/README.md): espeak-ng-data
ships Japanese only as mbrola voices, and without the mbrola diphone data
the fallback synthesis is not intelligible to the transcription engine.
The Japanese fixtures therefore currently measure the synthesizer more
than the engine, and the Japanese cases are report-only in cases.json.
Regenerate them once a real Japanese voice fixture is available.

Each sentence is synthesized separately and joined with a fixed silence gap,
so sentence timing in the fixture is deterministic. All fixtures are
16 kHz mono WAV, the format the transcription engine consumes after the
app's conversion step.

Requirements: ffmpeg on PATH; espeak-ng on PATH for the Japanese cases
(the generated WAV files are committed, so running the evaluation itself
does not need either tool).

Usage: .venv/bin/python eval/generate_fixtures.py [--only CASE_ID ...]
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
SAMPLE_RATE = 16000
GAP_SECONDS = 0.8


def _run(command: list[str]) -> None:
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _synthesize_english(sentence: str, out_path: Path) -> None:
    text = sentence.replace("'", "")
    _run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"flite=text='{text}':voice=slt",
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "1",
            str(out_path),
        ]
    )


def _synthesize_japanese(sentence: str, out_path: Path, work_dir: Path) -> None:
    raw_path = work_dir / (out_path.stem + "-raw.wav")
    _run(["espeak-ng", "-v", "ja", "-s", "130", "-w", str(raw_path), sentence])
    _run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(raw_path),
            "-ar",
            str(SAMPLE_RATE),
            "-ac",
            "1",
            str(out_path),
        ]
    )


def _silence(out_path: Path) -> None:
    _run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"anullsrc=r={SAMPLE_RATE}:cl=mono",
            "-t",
            str(GAP_SECONDS),
            str(out_path),
        ]
    )


def build_fixture(case: dict, work_dir: Path) -> Path:
    parts: list[Path] = []
    gap_path = work_dir / "gap.wav"
    _silence(gap_path)
    for index, sentence in enumerate(case["sentences"]):
        part_path = work_dir / f"part-{index:02d}.wav"
        if case["synth"] == "flite":
            _synthesize_english(sentence["text"], part_path)
        elif case["synth"] == "espeak-ng":
            _synthesize_japanese(sentence.get("tts_text", sentence["text"]), part_path, work_dir)
        else:
            raise ValueError(f"unknown synth: {case['synth']}")
        if index:
            parts.append(gap_path)
        parts.append(part_path)
    list_path = work_dir / "concat.txt"
    list_path.write_text("".join(f"file '{part}'\n" for part in parts), encoding="utf-8")
    fixture_path = EVAL_DIR / case["fixture"]
    fixture_path.parent.mkdir(parents=True, exist_ok=True)
    _run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(list_path),
            "-c",
            "copy",
            str(fixture_path),
        ]
    )
    return fixture_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate Mojika evaluation fixtures.")
    parser.add_argument("--only", nargs="*", default=None, help="case ids to generate (default: all)")
    args = parser.parse_args(argv)

    if shutil.which("ffmpeg") is None:
        print("error: ffmpeg not found on PATH", file=sys.stderr)
        return 1
    cases = json.loads((EVAL_DIR / "cases.json").read_text(encoding="utf-8"))["cases"]
    selected = [c for c in cases if args.only is None or c["id"] in args.only]
    if any(c["synth"] == "espeak-ng" for c in selected) and shutil.which("espeak-ng") is None:
        print("error: espeak-ng not found on PATH (needed for Japanese cases)", file=sys.stderr)
        return 1
    for case in selected:
        with tempfile.TemporaryDirectory() as tmp:
            fixture = build_fixture(case, Path(tmp))
        print(f"generated: {fixture.relative_to(EVAL_DIR.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
