"""Command-line transcription switches."""

import pytest

from moji.cli import build_parser


def test_vad_filter_defaults_on_and_can_be_disabled():
    parser = build_parser()
    assert parser.parse_args(["input.wav"]).vad_filter is True
    assert parser.parse_args(["input.wav", "--no-vad-filter"]).vad_filter is False
    assert parser.parse_args(["input.wav", "--vad-filter"]).vad_filter is True


def test_vad_threshold_defaults_to_none_and_parses_a_value():
    parser = build_parser()
    assert parser.parse_args(["input.wav"]).vad_threshold is None
    assert parser.parse_args(["input.wav", "--vad-threshold", "0.3"]).vad_threshold == 0.3


def test_vad_threshold_rejects_non_numeric_and_out_of_range_values():
    parser = build_parser()
    for raw in ("abc", "1.5", "-0.1", "nan"):
        with pytest.raises(SystemExit):
            parser.parse_args(["input.wav", "--vad-threshold", raw])
