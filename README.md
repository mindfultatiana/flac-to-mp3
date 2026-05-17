# flac-to-mp3

A Python CLI utility for batch-converting FLAC audio files to MP3, with input validation, configurable bitrate, and idempotent re-runs.

---

## Problem Statement

FLAC is an excellent archival format — lossless, open, well-supported by music libraries — but it is bulky and not universally playable. Many portable devices, car stereos, browsers, and older media players still expect MP3. Converting a single file with a GUI is easy; batch-converting a whole library while preserving folder structure is tedious and error-prone.

Raw command-line tools like `ffmpeg` and `lame` are powerful but unforgiving: a typo in the bitrate or path can produce silent failures, garbled files, or junk written to the wrong directory. This script wraps `ffmpeg` (via `pydub`) with input validation, structured logging, and safe defaults so a batch conversion either succeeds cleanly or fails loudly with an actionable error message.

---

## Features

- Single-file or recursive directory conversion
- Mirrors source folder structure into the output directory
- **Preserves ID3 tags and album art** — Vorbis Comments (title, artist, album, track number, etc.) and embedded cover art are copied from the FLAC source to the MP3 output as ID3v2.4 frames
- Bitrate whitelist — rejects invalid encoder settings before invoking `ffmpeg`
- Optional resampling to a target sample rate
- Idempotent by default — skips already-converted files unless `--overwrite` is passed
- Per-file error isolation — one bad file won't stop the batch
- Exit codes suitable for cron jobs and shell pipelines
- 36 unit tests with `pytest` (run without real audio or `ffmpeg` installed)

---

## Quick Start
Download newest release [HERE](https://github.com/mindfultatiana/flac-to-mp3/releases)

```bash
# Python dependencies
pip install pydub mutagen

# System dependency (ffmpeg must be on PATH)
#   macOS:   brew install ffmpeg
#   Ubuntu:  sudo apt install ffmpeg
#   Windows: download from https://ffmpeg.org and add to PATH

# Convert a single file
python flac_to_mp3.py song.flac

# Convert a whole library at 320 kbps, mirroring structure into ./mp3_out
python flac_to_mp3.py ./music --recursive -o ./mp3_out -b 320k
```

For detailed installation steps and environment information, see [ReproducibilityNotes](https://github.com/mindfultatiana/flac-to-mp3/blob/main/ReproducibilityNotes.md).

---

## CLI Options

| Flag | Long form | Description | Default |
|---|---|---|---|
| `input` | — | Path to a `.flac` file or directory (positional) | required |
| `-o` | `--output-dir` | Where to write MP3s | input directory |
| `-b` | `--bitrate` | MP3 bitrate (`64k`, `96k`, `128k`, `160k`, `192k`, `224k`, `256k`, `320k`) | `192k` |
| `-s` | `--sample-rate` | Resample to target sample rate in Hz | preserve source |
| `-r` | `--recursive` | Recurse into subdirectories | off |
|  | `--overwrite` | Overwrite existing MP3s | off (skip) |
|  | `--no-metadata` | Skip copying ID3 tags and album art | off (copy) |
| `-v` | `--verbose` | Enable debug logging | off |

---

## Testing

```bash
pip install pytest
python -m pytest test_flac_to_mp3.py -v
```

Tests mock `pydub` so they run on any machine without real audio files or `ffmpeg`.

---

## Tech Stack

- **Python** 3.9+
- **pydub** — high-level audio manipulation library
- **mutagen** — read FLAC Vorbis Comments and write ID3 tags
- **ffmpeg** — audio codec backend (system dependency)
- **pytest** — testing framework
- **argparse**, **pathlib**, **logging** — Python standard library

---

## Repository Structure

```bash
flac-to-mp3/
├── flac_to_mp3.py            # Main script
├── test_flac_to_mp3.py       # Unit tests
├── requirements.txt          # Python dependencies
├── README.md
├── ReproducibilityNotes.md
└── LICENSE
```

---

## Security Considerations

- **Input validation.** Bitrates and sample rates are checked against a whitelist before being passed to `ffmpeg`, preventing arbitrary parameter injection into the encoder.
- **No network access.** The tool reads and writes local files only — no credentials, no telemetry, no remote endpoints.
- **Dependency surface.** `pydub` is a thin Python wrapper around the `ffmpeg` binary. Both should be kept current; `ffmpeg` in particular has occasional CVEs in codec parsing.
- **Filesystem boundaries.** Paths are resolved with `pathlib.Path.resolve()`. This script trusts the local filesystem context and is not designed to be exposed as a network service without additional path-traversal protections.
- **Pinned versions.** See `requirements.txt` for tested dependency versions.

---

## Future Work

- Parallel batch processing using `concurrent.futures.ProcessPoolExecutor`
- Support additional input formats (WAV, AIFF, OGG, M4A)
- Optional progress bar for large libraries
- Optional ReplayGain pass for consistent loudness across an album
- Configurable tag mapping (e.g., expose which Vorbis fields map to which ID3 frames)
- Lightweight GUI wrapper for non-technical users

---

## Reproducibility

See [ReproducibilityNotes](https://github.com/mindfultatiana/flac-to-mp3/blob/main/ReproducibilityNotes.md) for environment details, software versions, installation steps, and known issues.

---

## License

MIT
