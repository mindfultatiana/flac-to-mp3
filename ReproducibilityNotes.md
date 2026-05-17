# Reproducibility Notes

## Environment

### Hardware (development machine)

- **CPU**: Intel Core i9-12900K (16 cores, 3.2 GHz base)
- **RAM**: 32 GB DDR4-3600 (2 × 16 GB)
- **Storage**: Samsung 970 EVO Plus 2 TB NVMe SSD

> This script does not use the GPU. Any modern x86_64 or ARM machine with `ffmpeg` support will produce identical MP3 output. Encoding speed scales primarily with CPU single-thread performance and disk I/O.

### Operating System

- **Windows 11** — developed and regularly tested on this platform
- macOS and Linux are supported but not regularly tested

---

## Software Versions

| Software | Version |
|---|---|
| Python | 3.9 or newer (3.12 used during development) |
| pydub | 0.25.1 |
| mutagen | 1.47.0 |
| ffmpeg | 4.x or newer |
| pytest | 7.x or newer (development only) |

Suggested `requirements.txt`:

```
pydub==0.25.1
mutagen==1.47.0
pytest>=7.0
```

---

## Installation

```bash
git clone https://github.com/mindfultatiana/flac-to-mp3.git
cd flac-to-mp3

# Optional but recommended: virtual environment
python -m venv venv

# Activate the venv
#   Windows:        venv\Scripts\activate
#   macOS/Linux:    source venv/bin/activate

pip install -r requirements.txt
```

`ffmpeg` is a system dependency and must be installed separately and present on `PATH`:

- **Windows**: download a build from <https://ffmpeg.org>, extract it, and add the `bin/` folder to your system `PATH`.
- **macOS**: `brew install ffmpeg`
- **Ubuntu/Debian**: `sudo apt install ffmpeg`

Verify with:

```bash
ffmpeg -version
```

The script will fail fast with a clear error message if `ffmpeg` is missing.

---

## Running the Tool

### Convert a single file

```bash
python flac_to_mp3.py path/to/song.flac
```

### Convert a directory at 320 kbps, recursing into subfolders

```bash
python flac_to_mp3.py path/to/music --recursive -o path/to/output -b 320k
```

### Run the test suite

```bash
python -m pytest test_flac_to_mp3.py -v
```

All 36 tests should pass in under one second on the reference hardware.

---

## Known Issues

- **Metadata coverage is intentionally narrow.** The script maps the most common Vorbis Comment fields (title, artist, album artist, album, date, track number, disc number, genre, composer) and all embedded Picture blocks. Less-common fields (lyrics, BPM, replay gain, custom comments) are not currently translated.
- **No parallel processing.** Files are converted sequentially; batch jobs are CPU-bound on a single core even on multi-core machines.
- **`ffmpeg` must be on PATH.** Windows users in particular sometimes miss the PATH step after extracting the binary.
- **Mixed-case extensions.** Both `.flac` and `.FLAC` are matched, but mixed-case variants like `.Flac` are not currently picked up.
- **Bracketed folder names.** Paths containing brackets (e.g., `Flower Boy [E]`) are handled correctly by `pathlib`, but be aware that brackets are special characters in many shell glob expansions — always quote such paths when running from a shell.

---

## Security Notes

- **No credentials or API keys.** This is a local-only utility; there are no secrets to manage.
- **No network access.** The script does not phone home, fetch updates, or call any remote service.
- **No production hardening.** Intended for personal/desktop use. Not designed to run as a network service, in a multi-tenant environment, or against untrusted user-supplied paths.
- **Dependency security.** `ffmpeg` occasionally has CVEs in codec parsing; keep both `ffmpeg` and `pydub` current.
