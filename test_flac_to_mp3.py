"""
Unit tests for flac_to_mp3.

Run with:
    python -m pytest test_flac_to_mp3.py -v

Tests mock pydub/ffmpeg so they run on any machine without real audio files.
"""
from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import flac_to_mp3
from flac_to_mp3 import (
    ConversionResult,
    compute_destination,
    convert_file,
    convert_path,
    iter_flac_files,
    main,
    resolve_input_path,
    resolve_output_dir,
    validate_bitrate,
    validate_sample_rate,
)


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


class TestValidation:
    def test_valid_bitrate_returns_value(self) -> None:
        assert validate_bitrate("192k") == "192k"

    def test_invalid_bitrate_raises(self) -> None:
        with pytest.raises(ValueError, match="Unsupported bitrate"):
            validate_bitrate("999k")

    def test_invalid_bitrate_no_units_raises(self) -> None:
        with pytest.raises(ValueError):
            validate_bitrate("192")

    def test_valid_sample_rates(self) -> None:
        assert validate_sample_rate(None) is None
        assert validate_sample_rate(44100) == 44100
        assert validate_sample_rate(48000) == 48000

    def test_invalid_sample_rate_raises(self) -> None:
        with pytest.raises(ValueError, match="Unsupported sample rate"):
            validate_sample_rate(12345)


# ---------------------------------------------------------------------------
# Path resolution
# ---------------------------------------------------------------------------


class TestPathResolution:
    def test_resolve_input_path_missing_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FileNotFoundError):
            resolve_input_path(tmp_path / "nope.flac")

    def test_resolve_input_path_existing(self, tmp_path: Path) -> None:
        f = tmp_path / "song.flac"
        f.touch()
        assert resolve_input_path(f) == f.resolve()

    def test_resolve_output_dir_creates(self, tmp_path: Path) -> None:
        target = tmp_path / "new" / "nested"
        result = resolve_output_dir(target, fallback=tmp_path)
        assert result.exists() and result.is_dir()

    def test_resolve_output_dir_fallback(self, tmp_path: Path) -> None:
        result = resolve_output_dir(None, fallback=tmp_path)
        assert result == tmp_path.resolve()


# ---------------------------------------------------------------------------
# File discovery
# ---------------------------------------------------------------------------


class TestIterFlacFiles:
    def test_single_file_yields_itself(self, tmp_path: Path) -> None:
        f = tmp_path / "track.flac"
        f.touch()
        assert list(iter_flac_files(f, recursive=False)) == [f]

    def test_single_file_wrong_extension_raises(self, tmp_path: Path) -> None:
        f = tmp_path / "track.wav"
        f.touch()
        with pytest.raises(ValueError, match="Expected"):
            list(iter_flac_files(f, recursive=False))

    def test_directory_non_recursive(self, tmp_path: Path) -> None:
        (tmp_path / "a.flac").touch()
        (tmp_path / "b.flac").touch()
        (tmp_path / "ignore.mp3").touch()
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "c.flac").touch()

        result = sorted(iter_flac_files(tmp_path, recursive=False))
        names = [p.name for p in result]
        assert names == ["a.flac", "b.flac"]

    def test_directory_recursive(self, tmp_path: Path) -> None:
        (tmp_path / "a.flac").touch()
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "c.flac").touch()

        result = sorted(iter_flac_files(tmp_path, recursive=True))
        names = sorted(p.name for p in result)
        assert names == ["a.flac", "c.flac"]

    def test_empty_directory_yields_nothing(self, tmp_path: Path) -> None:
        assert list(iter_flac_files(tmp_path, recursive=True)) == []


# ---------------------------------------------------------------------------
# Destination computation
# ---------------------------------------------------------------------------


class TestComputeDestination:
    def test_single_file_destination(self, tmp_path: Path) -> None:
        src = tmp_path / "song.flac"
        out = tmp_path / "out"
        dst = compute_destination(src, src, out)
        assert dst == out / "song.mp3"

    def test_nested_file_mirrors_structure(self, tmp_path: Path) -> None:
        root = tmp_path / "music"
        nested = root / "album" / "track.flac"
        out = tmp_path / "out"
        dst = compute_destination(nested, root, out)
        assert dst == out / "album" / "track.mp3"


# ---------------------------------------------------------------------------
# Conversion (mocked)
# ---------------------------------------------------------------------------


class TestConvertFile:
    def test_missing_source_returns_failure(self, tmp_path: Path) -> None:
        result = convert_file(tmp_path / "ghost.flac", tmp_path / "out.mp3")
        assert not result.success
        assert "not found" in (result.error or "")

    def test_skip_existing_without_overwrite(self, tmp_path: Path) -> None:
        src = tmp_path / "song.flac"
        src.touch()
        dst = tmp_path / "song.mp3"
        dst.touch()
        result = convert_file(src, dst, overwrite=False)
        assert result.success and result.skipped

    @patch("flac_to_mp3.AudioSegment")
    def test_overwrite_calls_export(
        self, mock_segment: MagicMock, tmp_path: Path
    ) -> None:
        src = tmp_path / "song.flac"
        src.touch()
        dst = tmp_path / "song.mp3"
        dst.touch()

        mock_audio = MagicMock()
        mock_audio.frame_rate = 44100
        mock_segment.from_file.return_value = mock_audio

        result = convert_file(src, dst, overwrite=True)
        assert result.success and not result.skipped
        mock_segment.from_file.assert_called_once_with(src, format="flac")
        mock_audio.export.assert_called_once_with(dst, format="mp3", bitrate="192k")

    @patch("flac_to_mp3.AudioSegment")
    def test_resample_when_sample_rate_differs(
        self, mock_segment: MagicMock, tmp_path: Path
    ) -> None:
        src = tmp_path / "song.flac"
        src.touch()
        dst = tmp_path / "song.mp3"

        mock_audio = MagicMock()
        mock_audio.frame_rate = 96000  # source rate
        mock_audio.set_frame_rate.return_value = mock_audio
        mock_segment.from_file.return_value = mock_audio

        convert_file(src, dst, sample_rate=44100)
        mock_audio.set_frame_rate.assert_called_once_with(44100)

    @patch("flac_to_mp3.AudioSegment")
    def test_no_resample_when_already_matches(
        self, mock_segment: MagicMock, tmp_path: Path
    ) -> None:
        src = tmp_path / "song.flac"
        src.touch()
        dst = tmp_path / "song.mp3"

        mock_audio = MagicMock()
        mock_audio.frame_rate = 44100
        mock_segment.from_file.return_value = mock_audio

        convert_file(src, dst, sample_rate=44100)
        mock_audio.set_frame_rate.assert_not_called()

    @patch("flac_to_mp3.AudioSegment")
    def test_decode_error_caught(
        self, mock_segment: MagicMock, tmp_path: Path
    ) -> None:
        src = tmp_path / "song.flac"
        src.touch()
        dst = tmp_path / "song.mp3"

        mock_segment.from_file.side_effect = flac_to_mp3.CouldntDecodeError("bad bytes")

        result = convert_file(src, dst)
        assert not result.success
        assert "Could not decode" in (result.error or "")

    @patch("flac_to_mp3.AudioSegment")
    def test_creates_parent_directories(
        self, mock_segment: MagicMock, tmp_path: Path
    ) -> None:
        src = tmp_path / "song.flac"
        src.touch()
        dst = tmp_path / "deep" / "nested" / "song.mp3"

        mock_audio = MagicMock()
        mock_audio.frame_rate = 44100
        mock_segment.from_file.return_value = mock_audio

        result = convert_file(src, dst)
        assert result.success
        assert dst.parent.exists()

    def test_invalid_bitrate_rejected(self, tmp_path: Path) -> None:
        src = tmp_path / "song.flac"
        src.touch()
        with pytest.raises(ValueError):
            convert_file(src, tmp_path / "x.mp3", bitrate="999k")


# ---------------------------------------------------------------------------
# Batch conversion
# ---------------------------------------------------------------------------


class TestConvertPath:
    @patch("flac_to_mp3.AudioSegment")
    def test_empty_directory_returns_empty(
        self, _mock: MagicMock, tmp_path: Path
    ) -> None:
        out = tmp_path / "out"
        out.mkdir()
        results = convert_path(tmp_path, out)
        assert results == []

    @patch("flac_to_mp3.AudioSegment")
    def test_processes_multiple_files(
        self, mock_segment: MagicMock, tmp_path: Path
    ) -> None:
        for name in ("a.flac", "b.flac", "c.flac"):
            (tmp_path / name).touch()
        out = tmp_path / "out"

        mock_audio = MagicMock()
        mock_audio.frame_rate = 44100
        mock_segment.from_file.return_value = mock_audio

        results = convert_path(tmp_path, out)
        assert len(results) == 3
        assert all(r.success for r in results)


# ---------------------------------------------------------------------------
# CLI smoke tests
# ---------------------------------------------------------------------------


class TestCLI:
    @patch("flac_to_mp3.ensure_ffmpeg_available")
    @patch("flac_to_mp3.AudioSegment")
    def test_main_missing_input_returns_2(
        self, _seg: MagicMock, _ff: MagicMock, tmp_path: Path
    ) -> None:
        code = main([str(tmp_path / "nope.flac")])
        assert code == 2

    @patch("flac_to_mp3.ensure_ffmpeg_available")
    @patch("flac_to_mp3.AudioSegment")
    def test_main_happy_path_returns_0(
        self, mock_segment: MagicMock, _ff: MagicMock, tmp_path: Path
    ) -> None:
        src = tmp_path / "song.flac"
        src.touch()

        mock_audio = MagicMock()
        mock_audio.frame_rate = 44100
        mock_segment.from_file.return_value = mock_audio

        code = main([str(src), "-o", str(tmp_path / "out")])
        assert code == 0

    @patch("flac_to_mp3.ensure_ffmpeg_available")
    def test_main_bad_bitrate_returns_2(
        self, _ff: MagicMock, tmp_path: Path
    ) -> None:
        src = tmp_path / "song.flac"
        src.touch()
        code = main([str(src), "-b", "999k"])
        assert code == 2
