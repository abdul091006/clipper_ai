from pathlib import Path
from tempfile import TemporaryDirectory
import os
import sys
import types
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from clipper_ai.downloader import YouTubeDownloader, is_retryable_download_error


class FakeMediaInfo:
    has_video = True
    has_audio = True
    width = 1920
    height = 1080
    duration_seconds = 42.0


class FakeMediaInspector:
    def inspect(self, path: Path) -> FakeMediaInfo:
        return FakeMediaInfo()


class YouTubeDownloaderTest(unittest.TestCase):
    def test_retries_temporary_dns_failure(self) -> None:
        attempts = {"count": 0}
        previous_module = sys.modules.get("yt_dlp")
        previous_delay = os.environ.get("YTDLP_DOWNLOAD_RETRY_DELAY_SECONDS")
        previous_attempts = os.environ.get("YTDLP_DOWNLOAD_ATTEMPTS")
        os.environ["YTDLP_DOWNLOAD_RETRY_DELAY_SECONDS"] = "0"
        os.environ["YTDLP_DOWNLOAD_ATTEMPTS"] = "2"

        class FakeYoutubeDL:
            def __init__(self, options: dict[str, object]) -> None:
                self.options = options

            def __enter__(self) -> "FakeYoutubeDL":
                return self

            def __exit__(self, *_args: object) -> None:
                return None

            def extract_info(self, _url: str, download: bool) -> dict[str, object]:
                attempts["count"] += 1
                if attempts["count"] == 1:
                    raise RuntimeError("[Errno -3] Temporary failure in name resolution")
                Path(self.options["outtmpl"].replace("%(ext)s", "mp4")).write_bytes(b"video")
                return {
                    "id": "video-id",
                    "title": "Example",
                    "duration": 42,
                    "width": 1920,
                    "height": 1080,
                }

        fake_module = types.SimpleNamespace(YoutubeDL=FakeYoutubeDL)
        sys.modules["yt_dlp"] = fake_module

        try:
            with TemporaryDirectory() as temporary_directory:
                asset = YouTubeDownloader(FakeMediaInspector()).download(
                    "https://youtube.com/watch?v=test",
                    Path(temporary_directory),
                    {"job_id": "job-1"},
                )
        finally:
            if previous_module is None:
                sys.modules.pop("yt_dlp", None)
            else:
                sys.modules["yt_dlp"] = previous_module
            restore_env("YTDLP_DOWNLOAD_RETRY_DELAY_SECONDS", previous_delay)
            restore_env("YTDLP_DOWNLOAD_ATTEMPTS", previous_attempts)

        self.assertEqual(attempts["count"], 2)
        self.assertEqual(asset.video_id, "video-id")
        self.assertEqual(asset.duration_seconds, 42.0)

    def test_detects_retryable_dns_error(self) -> None:
        self.assertTrue(
            is_retryable_download_error(
                RuntimeError("[Errno -3] Temporary failure in name resolution")
            )
        )
        self.assertFalse(is_retryable_download_error(RuntimeError("private video")))


def restore_env(name: str, value: str | None) -> None:
    if value is None:
        os.environ.pop(name, None)
    else:
        os.environ[name] = value


if __name__ == "__main__":
    unittest.main()
