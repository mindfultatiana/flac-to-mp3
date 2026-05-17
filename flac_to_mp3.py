"""
FLAC to MP3 batch converter.

Converts a single .flac file or every .flac file in a directory tree to .mp3
using pydub (which delegates to ffmpeg). Vorbis Comment tags and embedded
album art are translated to ID3v2.4 frames on the output MP3. Designed to be
safe to run repeatedly: skips files that are already converted unless
--overwrite is passed, validates inputs before touching the filesystem, and
logs everything.

System requirements:
    - Python 3.9+
    - ffmpeg installed and on PATH (https://ffmpeg.org/download.html)
    - pip install pydub mutagen

Usage:
    python flac_to_mp3.py /path/to/file.flac
    python flac_to_mp3.py /path/to/music_folder --recursive --bitrate 320k
    python flac_to_mp3.py ./input -o ./output --overwrite -v
    python flac_to_mp3.py ./input --no-metadata        # skip tag copying
"""
from __future__ import annotations

import argparse
import logging
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Sequence

try:
    from pydub import AudioSegment
    from pydub.exceptions import CouldntDecodeError
except ImportError as exc:  # pragma: no cover - import guard
    raise SystemExit(
        "Missing dependency 'pydub'. Install with: pip install pydub"
    ) from exc

try:
    from mutagen import MutagenError
    from mutagen.flac import FLAC
    from mutagen.id3 import (
        APIC,
        ID3,
        TALB,
        TCOM,
        TCON,
        TDRC,
        TIT2,
        TPE1,
        TPE2,
        TPOS,
        TRCK,
    )
    _MUTAGEN_AVAILABLE = True
except ImportError:  # pragma: no cover - optional dependency
    _MUTAGEN_AVAILABLE = False


logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants & validation rules
# ---------------------------------------------------------------------------

SUPPORTED_INPUT_SUFFIX = ".flac"
OUTPUT_SUFFIX = ".mp3"

# Whitelist of bitrates pydub/ffmpeg's libmp3lame accepts cleanly.
ALLOWED_BITRATES: frozenset[str] = frozenset(
    {"64k", "96k", "128k", "160k", "192k", "224k", "256k", "320k"}
)

# Whitelist of sample rates. None means "preserve source".
ALLOWED_SAMPLE_RATES: frozenset[int | None] = frozenset({None, 22050, 44100, 48000})


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ConversionResult:
    """Outcome of converting a single file."""

    source: Path
    destination: Path
    success: bool
    skipped: bool = False
    error: str | None = None


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------


def validate_bitrate(bitrate: str) -> str:
    """Ensure the requested MP3 bitrate is in the supported whitelist."""
    if bitrate not in ALLOWED_BITRATES:
        raise ValueError(
            f"Unsupported bitrate {bitrate!r}. "
            f"Allowed: {sorted(ALLOWED_BITRATES)}"
        )
    return bitrate


def validate_sample_rate(sample_rate: int | None) -> int | None:
    """Ensure the requested sample rate is in the supported whitelist."""
    if sample_rate not in ALLOWED_SAMPLE_RATES:
        raise ValueError(
            f"Unsupported sample rate {sample_rate!r}. "
            f"Allowed: {sorted(r for r in ALLOWED_SAMPLE_RATES if r is not None)} "
            f"or omit to preserve the source rate."
        )
    return sample_rate


def ensure_ffmpeg_available() -> None:
    """Fail fast with a clear message if ffmpeg isn't installed."""
    if shutil.which("ffmpeg") is None:
        raise RuntimeError(
            "ffmpeg was not found on PATH. Install it from https://ffmpeg.org "
            "or via your package manager (e.g. `brew install ffmpeg`, "
            "`apt install ffmpeg`)."
        )


def resolve_input_path(raw: str | Path) -> Path:
    """Resolve and validate the input path."""
    path = Path(raw).expanduser().resolve()
    if not path.exists():
        raise FileNotFoundError(f"Input path does not exist: {path}")
    return path


def resolve_output_dir(raw: str | Path | None, fallback: Path) -> Path:
    """Resolve the output directory, creating it if necessary."""
    out_dir = Path(raw).expanduser().resolve() if raw else fallback
    out_dir.mkdir(parents=True, exist_ok=True)
    if not out_dir.is_dir():
        raise NotADirectoryError(f"Output path is not a directory: {out_dir}")
    return out_dir


# ---------------------------------------------------------------------------
# Core conversion
# ---------------------------------------------------------------------------


# Vorbis Comment field (lowercase) -> ID3v2.4 text frame class.
# Vorbis Comments support multiple values per key; ID3 text frames do too,
# so passing the list straight through preserves multi-value fields like
# multiple artists or composers.
_VORBIS_TO_ID3: dict[str, type] = {}
if _MUTAGEN_AVAILABLE:
    _VORBIS_TO_ID3 = {
        "title": TIT2,
        "artist": TPE1,
        "albumartist": TPE2,
        "album": TALB,
        "date": TDRC,
        "tracknumber": TRCK,
        "discnumber": TPOS,
        "genre": TCON,
        "composer": TCOM,
    }


def copy_metadata(source: Path, destination: Path) -> bool:
    """Copy Vorbis Comments and embedded pictures from FLAC to MP3 as ID3v2.4.

    Returns True if metadata was successfully written, False on any failure
    (mutagen missing, FLAC unreadable, MP3 unwritable, etc.). Failures are
    logged at WARNING but never raised — the MP3 audio data itself is still
    valid even when tagging fails.
    """
    if not _MUTAGEN_AVAILABLE:
        logger.warning(
            "mutagen is not installed; skipping metadata copy. "
            "Install with: pip install mutagen"
        )
        return False

    if not destination.is_file():
        logger.warning(
            "Cannot tag %s: destination MP3 does not exist", destination
        )
        return False

    try:
        flac_meta = FLAC(source)
    except (MutagenError, OSError) as exc:
        logger.warning("Could not read FLAC metadata from %s: %s", source, exc)
        return False

    try:
        id3 = ID3()

        for vorbis_key, frame_class in _VORBIS_TO_ID3.items():
            values = flac_meta.get(vorbis_key)
            if values:
                id3.add(frame_class(encoding=3, text=values))

        # Embedded album art lives in FLAC Picture blocks, separate from tags.
        for pic in flac_meta.pictures:
            id3.add(
                APIC(
                    encoding=3,
                    mime=pic.mime,
                    type=pic.type,
                    desc=pic.desc or "",
                    data=pic.data,
                )
            )

        id3.save(str(destination), v2_version=4)
        logger.debug("Copied %d tag(s) + %d picture(s) to %s",
                     len(id3), len(flac_meta.pictures), destination.name)
        return True
    except (MutagenError, OSError) as exc:
        logger.warning("Could not write ID3 tags to %s: %s", destination, exc)
        return False


def iter_flac_files(source: Path, recursive: bool) -> Iterable[Path]:
    """Yield every FLAC file under `source`.

    If `source` is itself a FLAC file, yield just that file.
    """
    if source.is_file():
        if source.suffix.lower() != SUPPORTED_INPUT_SUFFIX:
            raise ValueError(
                f"Expected a {SUPPORTED_INPUT_SUFFIX} file, got: {source.name}"
            )
        yield source
        return

    if not source.is_dir():
        raise ValueError(f"Source is neither a file nor a directory: {source}")

    pattern = f"**/*{SUPPORTED_INPUT_SUFFIX}" if recursive else f"*{SUPPORTED_INPUT_SUFFIX}"
    # case-insensitive match: glob is case-sensitive on Linux, so also try .FLAC
    yielded: set[Path] = set()
    for p in source.glob(pattern):
        if p.is_file() and p not in yielded:
            yielded.add(p)
            yield p
    for p in source.glob(pattern.replace(".flac", ".FLAC")):
        if p.is_file() and p not in yielded:
            yielded.add(p)
            yield p


def compute_destination(
    source_file: Path, source_root: Path, output_root: Path
) -> Path:
    """Mirror the source's relative path into the output directory."""
    if source_file == source_root:
        # single-file mode
        relative = Path(source_file.name)
    else:
        relative = source_file.relative_to(source_root)
    return (output_root / relative).with_suffix(OUTPUT_SUFFIX)


def convert_file(
    source: Path,
    destination: Path,
    bitrate: str = "192k",
    sample_rate: int | None = None,
    overwrite: bool = False,
    copy_tags: bool = True,
) -> ConversionResult:
    """Convert a single FLAC file to MP3.

    Returns a ConversionResult describing what happened. Never raises for
    expected per-file failures; raises only on programmer errors.

    If `copy_tags` is True (default), Vorbis Comments and embedded album art
    are copied to the resulting MP3 as ID3v2.4 frames. Tagging failures are
    logged but do not fail the conversion — the MP3 audio is still produced.
    """
    validate_bitrate(bitrate)
    validate_sample_rate(sample_rate)

    if not source.is_file():
        return ConversionResult(
            source=source,
            destination=destination,
            success=False,
            error=f"Source file not found: {source}",
        )

    if destination.exists() and not overwrite:
        logger.info("Skipping existing file: %s", destination)
        return ConversionResult(
            source=source, destination=destination, success=True, skipped=True
        )

    destination.parent.mkdir(parents=True, exist_ok=True)

    try:
        logger.debug("Decoding %s", source)
        audio = AudioSegment.from_file(source, format="flac")
        if sample_rate is not None and audio.frame_rate != sample_rate:
            logger.debug(
                "Resampling %s from %d Hz to %d Hz",
                source.name, audio.frame_rate, sample_rate,
            )
            audio = audio.set_frame_rate(sample_rate)

        logger.info("Encoding -> %s (%s)", destination, bitrate)
        audio.export(destination, format="mp3", bitrate=bitrate)
    except CouldntDecodeError as exc:
        logger.error("Decode failed for %s: %s", source, exc)
        return ConversionResult(
            source=source,
            destination=destination,
            success=False,
            error=f"Could not decode FLAC: {exc}",
        )
    except (OSError, ValueError) as exc:
        logger.error("Conversion failed for %s: %s", source, exc)
        return ConversionResult(
            source=source,
            destination=destination,
            success=False,
            error=str(exc),
        )

    if copy_tags:
        copy_metadata(source, destination)

    return ConversionResult(source=source, destination=destination, success=True)


def convert_path(
    input_path: Path,
    output_dir: Path,
    bitrate: str = "192k",
    sample_rate: int | None = None,
    recursive: bool = False,
    overwrite: bool = False,
    copy_tags: bool = True,
) -> list[ConversionResult]:
    """Convert one file or a whole directory of FLAC files to MP3."""
    source_root = input_path if input_path.is_dir() else input_path.parent
    results: list[ConversionResult] = []

    files = list(iter_flac_files(input_path, recursive=recursive))
    if not files:
        logger.warning("No %s files found under %s", SUPPORTED_INPUT_SUFFIX, input_path)
        return results

    logger.info("Found %d FLAC file(s) to process.", len(files))
    for src in files:
        dst = compute_destination(src, source_root, output_dir)
        result = convert_file(
            src,
            dst,
            bitrate=bitrate,
            sample_rate=sample_rate,
            overwrite=overwrite,
            copy_tags=copy_tags,
        )
        results.append(result)

    return results


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Convert FLAC audio files to MP3.",
    )
    parser.add_argument("input", help="Path to a .flac file or a directory.")
    parser.add_argument(
        "-o", "--output-dir",
        default=None,
        help="Where to write MP3s. Defaults to the input directory.",
    )
    parser.add_argument(
        "-b", "--bitrate",
        default="192k",
        help=f"MP3 bitrate. One of: {sorted(ALLOWED_BITRATES)}. Default: 192k.",
    )
    parser.add_argument(
        "-s", "--sample-rate",
        type=int,
        default=None,
        help="Resample to this sample rate (Hz). Omit to preserve source.",
    )
    parser.add_argument(
        "-r", "--recursive",
        action="store_true",
        help="Recurse into subdirectories when input is a directory.",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Overwrite existing .mp3 files (default: skip them).",
    )
    parser.add_argument(
        "--no-metadata",
        action="store_true",
        help="Skip copying ID3 tags and album art to the output MP3.",
    )
    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable debug logging.",
    )
    return parser


def configure_logging(verbose: bool) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )


def main(argv: Sequence[str] | None = None) -> int:
    args = build_arg_parser().parse_args(argv)
    configure_logging(args.verbose)

    try:
        ensure_ffmpeg_available()
        validate_bitrate(args.bitrate)
        validate_sample_rate(args.sample_rate)

        input_path = resolve_input_path(args.input)
        fallback_out = input_path if input_path.is_dir() else input_path.parent
        output_dir = resolve_output_dir(args.output_dir, fallback_out)

        results = convert_path(
            input_path=input_path,
            output_dir=output_dir,
            bitrate=args.bitrate,
            sample_rate=args.sample_rate,
            recursive=args.recursive,
            overwrite=args.overwrite,
            copy_tags=not args.no_metadata,
        )
    except (FileNotFoundError, NotADirectoryError, ValueError, RuntimeError) as exc:
        logger.error("%s", exc)
        return 2

    succeeded = sum(1 for r in results if r.success and not r.skipped)
    skipped = sum(1 for r in results if r.skipped)
    failed = sum(1 for r in results if not r.success)

    logger.info(
        "Done. Converted: %d | Skipped: %d | Failed: %d",
        succeeded, skipped, failed,
    )
    return 0 if failed == 0 else 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
