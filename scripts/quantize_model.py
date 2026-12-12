"""Re-quantize an existing CTranslate2 Whisper model directory.

Reads the float16 ``model.bin`` of a converted faster-whisper model and
writes a new model directory whose weights are stored as int8 (with
float16 kept for the non-quantized weights), using only ctranslate2's
own model-spec machinery -- the same code path the official converter
uses, minus the detour through the original framework checkpoint.

Usage:
    python scripts/quantize_model.py SOURCE_DIR OUTPUT_DIR [--quantization int8_float16]

The source directory is not modified. ``config.json``, ``tokenizer.json``
and ``vocabulary.txt`` are carried over from the source directory (the
runtime configuration is unchanged; only the weight storage changes).

One deliberate exception to "quantize everything": the decoder token
embeddings stay in float16. That matrix is also the output projection
(tied weights), so int8 noise in it distorts the logits of every token.
Measured on the eval set (2026-12-12): with embeddings quantized, the
long-form boundary case failed (2 of 12 sentences dropped, output/reference
length ratio 0.66 vs 0.93); with embeddings kept in float16, all gated
cases pass with the same CER as the float16 original (0.037) and the
model still shrinks from 483,546,902 to 284,237,445 bytes.
"""

from __future__ import annotations

import argparse
import shutil
import struct
import sys
from pathlib import Path

import numpy as np

_DTYPES = {
    0: np.dtype("<f4"),  # float32
    1: np.dtype("i1"),  # int8
    2: np.dtype("<i2"),  # int16
    3: np.dtype("<i4"),  # int32
    4: np.dtype("<f2"),  # float16
    5: np.dtype("<u2"),  # bfloat16 (raw bits; not expected in whisper models)
}


def _read_string(handle) -> str:
    (length,) = struct.unpack("<H", handle.read(2))
    data = handle.read(length)
    if data[-1:] != b"\x00":
        raise ValueError("malformed model.bin: string is not null-terminated")
    return data[:-1].decode("utf-8")


def parse_model_bin(path: Path) -> tuple[dict[str, np.ndarray], dict[str, str]]:
    """Parse a CTranslate2 model.bin into {name: array} plus aliases."""
    variables: dict[str, np.ndarray] = {}
    aliases: dict[str, str] = {}
    with path.open("rb") as handle:
        (version,) = struct.unpack("<I", handle.read(4))
        if version != 6:
            raise ValueError(f"unsupported model.bin binary version: {version}")
        spec_name = _read_string(handle)
        if spec_name != "WhisperSpec":
            raise ValueError(f"not a Whisper model: {spec_name}")
        (revision,) = struct.unpack("<I", handle.read(4))
        if revision != 3:
            raise ValueError(f"unsupported WhisperSpec revision: {revision}")
        (count,) = struct.unpack("<I", handle.read(4))
        for _ in range(count):
            name = _read_string(handle)
            (ndim,) = struct.unpack("<B", handle.read(1))
            dims = struct.unpack("<%dI" % ndim, handle.read(4 * ndim)) if ndim else ()
            (dtype_id,) = struct.unpack("<B", handle.read(1))
            (nbytes,) = struct.unpack("<I", handle.read(4))
            raw = handle.read(nbytes)
            dtype = _DTYPES[dtype_id]
            array = np.frombuffer(raw, dtype=dtype)
            variables[name] = array.reshape(dims) if dims else array[0]
        (alias_count,) = struct.unpack("<I", handle.read(4))
        for _ in range(alias_count):
            alias = _read_string(handle)
            aliases[alias] = _read_string(handle)
    return variables, aliases


def _architecture(variables: dict[str, np.ndarray]) -> tuple[int, int, int, int]:
    def layer_count(prefix: str) -> int:
        indices = set()
        for name in variables:
            parts = name.split("/")
            if len(parts) > 1 and parts[0] == prefix and parts[1].startswith("layer_"):
                suffix = parts[1][len("layer_"):]
                if suffix.isdigit():
                    indices.add(int(suffix))
        return max(indices) + 1 if indices else 0

    def num_heads(name: str) -> int:
        value = variables.get(name)
        if value is None:
            raise ValueError(f"cannot determine head count: {name} missing")
        return int(value)

    return (
        layer_count("encoder"),
        num_heads("encoder/num_heads"),
        layer_count("decoder"),
        num_heads("decoder/num_heads"),
    )


def convert(source_dir: Path, output_dir: Path, quantization: str) -> None:
    from ctranslate2.specs import WhisperSpec
    from ctranslate2.specs.model_spec import index_spec

    variables, aliases = parse_model_bin(source_dir / "model.bin")
    enc_layers, enc_heads, dec_layers, dec_heads = _architecture(variables)
    spec = WhisperSpec(enc_layers, enc_heads, dec_layers, dec_heads)

    for name, array in variables.items():
        parent_scope, _, attr = name.rpartition("/")
        setattr(index_spec(spec, parent_scope), attr, array)
    for alias, target in aliases.items():
        parent_scope, _, attr = alias.rpartition("/")
        setattr(index_spec(spec, parent_scope), attr, variables[target])

    tokens = (source_dir / "vocabulary.txt").read_text(encoding="utf-8").splitlines()
    spec.register_vocabulary(tokens)

    spec.validate()
    # optimize(quantization) offers no variable filter, so replicate its
    # two steps to keep the token embeddings unquantized (see module
    # docstring). ctranslate2 is pinned to the 4.x line by
    # faster-whisper's requirements, where these methods are stable.
    spec._alias_variables()
    spec._quantize(
        quantization,
        variable_filter=lambda name: not name.endswith("embeddings/weight"),
    )

    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True)
    spec.save(str(output_dir))
    # spec.save() also writes a vocabulary.json; the source layout (and
    # faster-whisper) uses vocabulary.txt, so drop the extra file.
    extra = output_dir / "vocabulary.json"
    if extra.exists():
        extra.unlink()
    # The runtime configuration and tokenizer files are unchanged by
    # quantization; copy the known-good originals over whatever the
    # spec serialized.
    for filename in ("config.json", "tokenizer.json", "vocabulary.txt"):
        shutil.copy(source_dir / filename, output_dir / filename)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_dir", type=Path, help="existing float16 model directory")
    parser.add_argument("output_dir", type=Path, help="directory to write the quantized model to")
    parser.add_argument("--quantization", default="int8_float16")
    args = parser.parse_args(argv)

    if not (args.source_dir / "model.bin").is_file():
        print(f"source model not found: {args.source_dir}", file=sys.stderr)
        return 1
    convert(args.source_dir, args.output_dir, args.quantization)
    source_size = (args.source_dir / "model.bin").stat().st_size
    output_size = (args.output_dir / "model.bin").stat().st_size
    print(f"model.bin: {source_size} -> {output_size} bytes ({output_size / source_size:.1%})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
