from __future__ import annotations

from dataclasses import dataclass
import json
import logging
from pathlib import Path
import shutil
import subprocess


logger = logging.getLogger("clipper_ai.editing.media")


class MediaProbeError(RuntimeError):
    """Raised when media metadata cannot be inspected."""


class MediaValidationError(RuntimeError):
    """Raised when a rendered output is not usable."""


@dataclass(frozen=True)
class MediaInfo:
    width: int | None = None
    height: int | None = None
    duration_seconds: float | None = None
    has_video: bool = False
    has_audio: bool = False


class MediaInspector:
    def __init__(self, ffprobe: str = "ffprobe", ffmpeg: str = "ffmpeg") -> None:
        self.ffprobe = ffprobe
        self.ffmpeg = ffmpeg

    def inspect(self, path: Path) -> MediaInfo:
        if shutil.which(self.ffprobe) is None:
            raise MediaProbeError(f"`{self.ffprobe}` was not found in PATH.")
        if not path.exists():
            raise MediaProbeError(f"Media file does not exist: {path}")

        process = subprocess.run(
            [
                self.ffprobe,
                "-v",
                "error",
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if process.returncode != 0:
            raise MediaProbeError(process.stderr.strip() or "ffprobe failed.")

        try:
            payload = json.loads(process.stdout or "{}")
        except json.JSONDecodeError as exc:
            raise MediaProbeError("ffprobe returned invalid JSON.") from exc

        streams = payload.get("streams", [])
        if not isinstance(streams, list):
            streams = []

        video_stream = next(
            (
                stream
                for stream in streams
                if isinstance(stream, dict) and stream.get("codec_type") == "video"
            ),
            None,
        )
        audio_stream = next(
            (
                stream
                for stream in streams
                if isinstance(stream, dict) and stream.get("codec_type") == "audio"
            ),
            None,
        )

        duration = self._float_or_none(
            (video_stream or {}).get("duration")
            or payload.get("format", {}).get("duration")
        )
        return MediaInfo(
            width=self._int_or_none((video_stream or {}).get("width")),
            height=self._int_or_none((video_stream or {}).get("height")),
            duration_seconds=duration,
            has_video=video_stream is not None,
            has_audio=audio_stream is not None,
        )

    def validate_rendered_video(self, path: Path, expected_duration: float) -> MediaInfo:
        if not path.exists():
            raise MediaValidationError(f"Rendered clip does not exist: {path}")
        if path.stat().st_size < 32 * 1024:
            raise MediaValidationError(f"Rendered clip is too small: {path.stat().st_size} bytes")

        info = self.inspect(path)
        if not info.has_video or not info.width or not info.height:
            raise MediaValidationError("Rendered clip has no readable video stream.")

        measured_duration = info.duration_seconds or expected_duration
        if measured_duration < max(1.0, min(expected_duration * 0.45, 5.0)):
            raise MediaValidationError(
                f"Rendered clip is too short: {measured_duration:.2f}s "
                f"for expected {expected_duration:.2f}s"
            )

        luma = self._sample_luma(path)
        if luma["frames"] <= 0:
            raise MediaValidationError("Rendered clip has no decodable video frames.")
        if luma["max"] <= 10 or (luma["mean"] <= 4.0 and luma["stdev"] <= 3.0):
            raise MediaValidationError(
                "Rendered clip looks black or visually empty "
                f"(mean={luma['mean']:.2f}, stdev={luma['stdev']:.2f}, max={luma['max']})."
            )

        return info

    def _sample_luma(self, path: Path) -> dict[str, float | int]:
        if shutil.which(self.ffmpeg) is None:
            raise MediaValidationError(f"`{self.ffmpeg}` was not found in PATH.")

        process = subprocess.run(
            [
                self.ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-i",
                str(path),
                "-an",
                "-vf",
                "crop=iw:trunc(ih*0.70):0:0,fps=1/6,scale=64:64,format=gray",
                "-frames:v",
                "5",
                "-f",
                "rawvideo",
                "pipe:1",
            ],
            capture_output=True,
            check=False,
        )
        if process.returncode != 0:
            error = process.stderr.decode("utf-8", errors="replace").strip()
            raise MediaValidationError(error or "Could not sample rendered video frames.")

        raw = process.stdout
        if not raw:
            return {"frames": 0, "mean": 0.0, "stdev": 0.0, "max": 0}

        mean = sum(raw) / len(raw)
        variance = sum((value - mean) ** 2 for value in raw) / len(raw)
        frame_size = 64 * 64
        return {
            "frames": max(1, len(raw) // frame_size),
            "mean": mean,
            "stdev": variance ** 0.5,
            "max": max(raw),
        }

    @staticmethod
    def _int_or_none(value: object) -> int | None:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return None
        return parsed if parsed > 0 else None

    @staticmethod
    def _float_or_none(value: object) -> float | None:
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return None
        return parsed if parsed > 0 else None
