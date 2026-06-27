from __future__ import annotations

import logging
import os
from pathlib import Path
import re
import time

from .editing.media import MediaInspector, MediaProbeError
from .models import VideoAsset
from .utils import ensure_dir

logger = logging.getLogger("clipper_ai.downloader")

TRANSIENT_DOWNLOAD_PATTERNS = [
    r"temporary failure in name resolution",
    r"name or service not known",
    r"failed to resolve",
    r"connection reset",
    r"connection aborted",
    r"timed out",
    r"timeout",
    r"network is unreachable",
    r"remote end closed connection",
    r"unable to download webpage",
]


class DownloadError(RuntimeError):
    """Raised when the source video cannot be downloaded."""


class YouTubeDownloader:
    def __init__(self, media_inspector: MediaInspector | None = None) -> None:
        self.media_inspector = media_inspector or MediaInspector()

    def download(
        self,
        url: str,
        output_dir: Path,
        log_context: dict[str, object] | None = None,
    ) -> VideoAsset:
        ensure_dir(output_dir)
        context = log_context or {}
        job_id = context.get("job_id", "-")
        logger.info("youtube download started job_id=%s url=%s output_dir=%s", job_id, url, output_dir)

        try:
            import yt_dlp
        except ImportError as exc:
            raise DownloadError(
                "yt-dlp is not installed. Install dependencies with `python -m pip install -e .`."
            ) from exc

        last_logged_bucket = -10

        def progress_hook(status: dict[str, object]) -> None:
            nonlocal last_logged_bucket
            state = status.get("status")
            if state == "downloading":
                total = status.get("total_bytes") or status.get("total_bytes_estimate")
                downloaded = status.get("downloaded_bytes") or 0
                if not total:
                    return

                percent = int(
                    min(100, max(0, (float(downloaded) / float(total)) * 100))
                )
                bucket = (percent // 10) * 10
                if bucket < last_logged_bucket + 10:
                    return

                last_logged_bucket = bucket
                logger.info(
                    "youtube download progress job_id=%s percent=%s downloaded_mb=%.1f total_mb=%.1f",
                    job_id,
                    bucket,
                    self._megabytes(downloaded),
                    self._megabytes(total),
                )
            elif state == "finished":
                logger.info(
                    "youtube media downloaded job_id=%s filename=%s",
                    job_id,
                    status.get("filename") or "-",
                )

        options = {
            "format": "bv*+ba/b",
            "merge_output_format": "mp4",
            "noplaylist": True,
            "outtmpl": str(output_dir / "source.%(ext)s"),
            "quiet": True,
            "noprogress": True,
            "no_warnings": True,
            "socket_timeout": float_env("YTDLP_SOCKET_TIMEOUT_SECONDS", 30.0),
            "retries": int_env("YTDLP_RETRIES", 10),
            "fragment_retries": int_env("YTDLP_FRAGMENT_RETRIES", 10),
            "extractor_retries": int_env("YTDLP_EXTRACTOR_RETRIES", 5),
            "progress_hooks": [progress_hook],
        }
        if bool_env("YTDLP_FORCE_IPV4", True):
            options["source_address"] = "0.0.0.0"

        attempts = max(1, int_env("YTDLP_DOWNLOAD_ATTEMPTS", 5))
        retry_delay = max(0.0, float_env("YTDLP_DOWNLOAD_RETRY_DELAY_SECONDS", 8.0))
        info: dict[str, object] | None = None

        for attempt in range(1, attempts + 1):
            try:
                logger.info(
                    "youtube download attempt job_id=%s attempt=%s max_attempts=%s",
                    job_id,
                    attempt,
                    attempts,
                )
                with yt_dlp.YoutubeDL(options) as ydl:
                    info = ydl.extract_info(url, download=True)
                break
            except Exception as exc:  # yt-dlp exposes several exception classes across versions.
                if attempt >= attempts or not is_retryable_download_error(exc):
                    raise DownloadError(f"Failed to download YouTube video: {exc}") from exc

                delay = min(60.0, retry_delay * attempt)
                logger.warning(
                    "youtube download transient failure job_id=%s attempt=%s max_attempts=%s "
                    "retry_in_seconds=%.1f error=%s",
                    job_id,
                    attempt,
                    attempts,
                    delay,
                    exc,
                )
                if delay > 0:
                    time.sleep(delay)

        if info is None:
            raise DownloadError("Failed to download YouTube video: no metadata returned.")

        video_path = self._find_downloaded_video(output_dir)
        probed_width = None
        probed_height = None
        probed_duration = None
        try:
            media_info = self.media_inspector.inspect(video_path)
            if not media_info.has_video:
                raise DownloadError(f"Downloaded media has no video stream: {video_path}")
            probed_width = media_info.width
            probed_height = media_info.height
            probed_duration = media_info.duration_seconds
            logger.info(
                "youtube media probed job_id=%s width=%s height=%s duration=%s has_audio=%s",
                job_id,
                probed_width,
                probed_height,
                probed_duration,
                media_info.has_audio,
            )
        except MediaProbeError as exc:
            logger.warning(
                "youtube media probe skipped job_id=%s path=%s error=%s",
                job_id,
                video_path,
                exc,
            )

        logger.info(
            "youtube download finished job_id=%s video_id=%s title=%s duration=%s path=%s",
            job_id,
            info.get("id") or "unknown",
            info.get("title") or "Untitled video",
            probed_duration or info.get("duration"),
            video_path,
        )
        return VideoAsset(
            source_url=url,
            video_id=str(info.get("id") or "unknown"),
            title=str(info.get("title") or "Untitled video"),
            path=video_path,
            duration_seconds=(
                probed_duration
                if probed_duration is not None
                else float(info["duration"]) if info.get("duration") is not None else None
            ),
            width=probed_width or (int(info["width"]) if info.get("width") else None),
            height=probed_height or (int(info["height"]) if info.get("height") else None),
        )

    @staticmethod
    def _find_downloaded_video(output_dir: Path) -> Path:
        candidates = sorted(
            [
                path
                for path in output_dir.glob("source.*")
                if path.suffix.lower() in {".mp4", ".mkv", ".mov", ".webm"}
            ],
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        if not candidates:
            raise DownloadError(f"No downloaded video found in {output_dir}.")

        preferred = next((path for path in candidates if path.suffix.lower() == ".mp4"), None)
        return preferred or candidates[0]

    @staticmethod
    def _megabytes(value: object) -> float:
        try:
            return float(value) / (1024 * 1024)
        except (TypeError, ValueError):
            return 0.0


def is_retryable_download_error(error: BaseException) -> bool:
    message = str(error).lower()
    return any(re.search(pattern, message) for pattern in TRANSIENT_DOWNLOAD_PATTERNS)


def int_env(name: str, fallback: int) -> int:
    try:
        return int(os.getenv(name, str(fallback)))
    except ValueError:
        return fallback


def float_env(name: str, fallback: float) -> float:
    try:
        return float(os.getenv(name, str(fallback)))
    except ValueError:
        return fallback


def bool_env(name: str, fallback: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return fallback
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}
