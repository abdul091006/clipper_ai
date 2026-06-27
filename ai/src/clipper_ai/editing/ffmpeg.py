from __future__ import annotations

from pathlib import Path
import shutil
import subprocess


class FFmpegError(RuntimeError):
    """Raised when ffmpeg cannot render the requested media."""


class FFmpegRunner:
    def __init__(self, executable: str = "ffmpeg") -> None:
        self.executable = executable

    def ensure_available(self) -> None:
        if shutil.which(self.executable) is None:
            raise FFmpegError(
                f"`{self.executable}` was not found in PATH. Install ffmpeg before rendering."
            )

    def run(self, args: list[str], cwd: Path | None = None) -> None:
        self.ensure_available()
        command = [self.executable, *args]
        process = subprocess.run(
            command,
            cwd=str(cwd) if cwd else None,
            capture_output=True,
            text=True,
            check=False,
        )
        if process.returncode != 0:
            output = "\n".join(part for part in [process.stdout, process.stderr] if part)
            raise FFmpegError(output.strip() or "ffmpeg failed without output.")

