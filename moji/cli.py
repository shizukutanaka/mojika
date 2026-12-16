"""Command-line runner used for local verification and packaging smoke tests."""

from __future__ import annotations

import argparse
import sys

from .pipeline import transcribe_media_file
from .transcriber import TranscriptionCancelled


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Transcribe one media file locally.")
    parser.add_argument("input", help="audio/video input file")
    parser.add_argument("--model-path", default=None, help="local faster-whisper model directory")
    parser.add_argument("--output-dir", default=None, help="directory for TXT/SRT/VTT outputs")
    parser.add_argument(
        "--vad-filter",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="enable faster-whisper voice activity detection (use --no-vad-filter to disable)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        result = transcribe_media_file(
            args.input,
            output_dir=args.output_dir,
            model_path=args.model_path,
            vad_filter=args.vad_filter,
            progress_callback=lambda fraction, stage: print(f"{stage}: {fraction * 100:.0f}%"),
        )
    except TranscriptionCancelled:
        print("cancelled", file=sys.stderr)
        return 130
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    print(f"detected_language: {result.transcript.detected_language}")
    for kind, path in result.output_paths.items():
        print(f"{kind}: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
