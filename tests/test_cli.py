"""Command-line transcription switches."""

from moji.cli import build_parser


def test_vad_filter_defaults_on_and_can_be_disabled():
    parser = build_parser()
    assert parser.parse_args(["input.wav"]).vad_filter is True
    assert parser.parse_args(["input.wav", "--no-vad-filter"]).vad_filter is False
    assert parser.parse_args(["input.wav", "--vad-filter"]).vad_filter is True
