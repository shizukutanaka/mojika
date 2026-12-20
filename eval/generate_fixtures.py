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

The nonspeech cases need no synthesizer at all: their fixtures are pure
silence ("silence") or a sequence of pure musical tones ("tones"),
generated sample-by-sample with the standard library so the audio is
exactly reproducible.

Requirements: ffmpeg on PATH; espeak-ng on PATH for the Japanese cases
(the generated WAV files are committed, so running the evaluation itself
does not need either tool).

Usage: .venv/bin/python eval/generate_fixtures.py [--only CASE_ID ...]
"""

from __future__ import annotations

import argparse
import array
import json
import math
import shutil
import subprocess
import sys
import tempfile
import wave
from collections.abc import Iterable
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
REPO_ROOT = EVAL_DIR.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(EVAL_DIR))

import run_eval  # noqa: E402

from moji.atomic_io import write_file_atomically  # noqa: E402

SAMPLE_RATE = 16000
GAP_SECONDS = 0.8
_WAV_MAX_FRAMES = (0xFFFFFFFF - 36) // 2
_WAV_WRITE_CHUNK_FRAMES = 8192

_KNOWN_SYNTHS = ("flite", "espeak-ng", "silence", "tones")
_NONSPEECH_SYNTHS = ("silence", "tones")


def validate_generation_case(case: dict, index: int) -> list[str]:
    label = f"cases[{index}] ({case['id']!r})"
    if "synth" not in case:
        return [f"skipping {label}: missing required key(s): synth"]

    problems = []
    synth = case["synth"]
    known_synth = False
    if not isinstance(synth, str):
        problems.append("synth must be a string")
    elif synth not in _KNOWN_SYNTHS:
        problems.append(f"unknown synth: {synth}")
    else:
        known_synth = True

    if known_synth and synth == "espeak-ng":
        for sentence_index, sentence in enumerate(case["sentences"]):
            if "tts_text" in sentence and not isinstance(sentence["tts_text"], str):
                problems.append(f"sentences[{sentence_index}].tts_text must be a string")

    if known_synth and synth in _NONSPEECH_SYNTHS and "duration_seconds" in case:
        duration = case["duration_seconds"]
        if (
            isinstance(duration, bool)
            or not isinstance(duration, (int, float))
            or (isinstance(duration, float) and not math.isfinite(duration))
        ):
            problems.append("duration_seconds must be a finite number when present")
        elif duration <= 0 or duration * SAMPLE_RATE < 1:
            problems.append("duration_seconds must produce at least one audio sample when present")
        elif duration * SAMPLE_RATE > _WAV_MAX_FRAMES:
            problems.append("duration_seconds must fit within the WAV format when present")
    return [f"skipping {label}: {problem}" for problem in problems]


def load_fixture_cases_detailed(path: str | Path | None = None) -> run_eval.CaseLoadResult:
    cases_path = Path(path) if path is not None else EVAL_DIR / "cases.json"
    try:
        document = json.loads(cases_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        return run_eval.CaseLoadResult([], [str(exc)])
    if not isinstance(document, dict):
        return run_eval.CaseLoadResult([], ["top-level value must be a JSON object"])
    if "cases" not in document:
        return run_eval.CaseLoadResult([], ["top-level object is missing required key: cases"])
    raw_cases = document["cases"]
    if not isinstance(raw_cases, list):
        return run_eval.CaseLoadResult([], ["cases must be an array"])

    cases = []
    problems = []
    for index, case in enumerate(raw_cases):
        case_problems = run_eval.validate_case(case, index)
        if case_problems:
            problems.extend(case_problems)
            continue
        generation_problems = validate_generation_case(case, index)
        if generation_problems:
            problems.extend(generation_problems)
        else:
            cases.append(case)
    return run_eval.CaseLoadResult(cases, problems)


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


def _pack_samples(samples: Iterable[float]) -> bytes:
    pcm = array.array(
        "h",
        (max(-32767, min(32767, int(round(sample * 32767)))) for sample in samples),
    )
    if sys.byteorder == "big":
        pcm.byteswap()
    return pcm.tobytes()


def _write_wav(path: Path, frame_chunks: Iterable[bytes]) -> None:
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        for frames in frame_chunks:
            wav.writeframes(frames)


def _zero_frame_chunks(total: int) -> Iterable[bytes]:
    chunk = b"\x00\x00" * min(total, _WAV_WRITE_CHUNK_FRAMES)
    remaining = total
    while remaining:
        count = min(remaining, _WAV_WRITE_CHUNK_FRAMES)
        yield chunk[: count * 2]
        remaining -= count


def _synthesize_silence(case: dict, out_path: Path) -> None:
    duration = float(case.get("duration_seconds", 20))
    _write_wav(out_path, _zero_frame_chunks(int(duration * SAMPLE_RATE)))


def _tone_frame_chunks(total: int) -> Iterable[bytes]:
    melody = [261.63, 329.63, 392.00, 523.25, 392.00, 329.63]  # C4 E4 G4 C5 G4 E4
    note_seconds = 2.0

    def sample_at(index: int) -> float:
        t = index / SAMPLE_RATE
        note = melody[int(t // note_seconds) % len(melody)]
        local = t % note_seconds
        envelope = min(1.0, local / 0.05, (note_seconds - local) / 0.05)
        value = sum(
            math.sin(2 * math.pi * note * harmonic * t) / harmonic
            for harmonic in (1, 2, 3)
        )
        return 0.25 * envelope * value

    for chunk_start in range(0, total, _WAV_WRITE_CHUNK_FRAMES):
        chunk_end = min(total, chunk_start + _WAV_WRITE_CHUNK_FRAMES)
        yield _pack_samples(sample_at(index) for index in range(chunk_start, chunk_end))


def _synthesize_tones(case: dict, out_path: Path) -> None:
    """A slow sequence of pure musical notes (sine + harmonics).

    Music-like audio with no speech at all: the classic input on which
    Whisper invents lyrics. Each note fades in and out so the fixture
    has clear note boundaries, like a simple synthesized melody.
    """
    duration = float(case.get("duration_seconds", 24))
    _write_wav(out_path, _tone_frame_chunks(int(duration * SAMPLE_RATE)))


def build_fixture(case: dict, work_dir: Path) -> Path:
    if case["synth"] in ("silence", "tones"):
        fixture_path = EVAL_DIR / case["fixture"]
        fixture_path.parent.mkdir(parents=True, exist_ok=True)

        def write_nonspeech_fixture(temporary_path: Path) -> None:
            if case["synth"] == "silence":
                _synthesize_silence(case, temporary_path)
            else:
                _synthesize_tones(case, temporary_path)

        write_file_atomically(fixture_path, write_nonspeech_fixture)
        return fixture_path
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

    def write_speech_fixture(temporary_path: Path) -> None:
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
                "-f",
                "wav",
                str(temporary_path),
            ]
        )

    write_file_atomically(fixture_path, write_speech_fixture)
    return fixture_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate Mojika evaluation fixtures.")
    parser.add_argument("--only", nargs="*", default=None, help="case ids to generate (default: all)")
    args = parser.parse_args(argv)

    loaded_cases = load_fixture_cases_detailed()
    if loaded_cases.problems:
        for problem in loaded_cases.problems:
            print(f"cases.json: {problem}", file=sys.stderr)
        print("cases.json: invalid fixture input; no fixtures were generated", file=sys.stderr)
        return 1
    selected = [c for c in loaded_cases.cases if args.only is None or c["id"] in args.only]
    if any(c["synth"] in ("flite", "espeak-ng") for c in selected) and shutil.which("ffmpeg") is None:
        print("error: ffmpeg not found on PATH", file=sys.stderr)
        return 1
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
