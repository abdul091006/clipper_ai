from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
import json


@dataclass(frozen=True)
class WordTimestamp:
    word: str
    start: float
    end: float


@dataclass(frozen=True)
class TranscriptSegment:
    id: int
    start: float
    end: float
    text: str
    words: list[WordTimestamp] = field(default_factory=list)


@dataclass(frozen=True)
class Transcript:
    video_id: str
    language: str | None
    duration_seconds: float | None
    segments: list[TranscriptSegment]

    @property
    def text(self) -> str:
        return " ".join(segment.text.strip() for segment in self.segments if segment.text.strip())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "Transcript":
        segments = []
        for segment in payload.get("segments", []):
            words = [WordTimestamp(**word) for word in segment.get("words", [])]
            segments.append(
                TranscriptSegment(
                    id=int(segment["id"]),
                    start=float(segment["start"]),
                    end=float(segment["end"]),
                    text=str(segment["text"]),
                    words=words,
                )
            )

        return cls(
            video_id=str(payload["video_id"]),
            language=payload.get("language"),
            duration_seconds=(
                float(payload["duration_seconds"])
                if payload.get("duration_seconds") is not None
                else None
            ),
            segments=segments,
        )

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "Transcript":
        return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))


@dataclass(frozen=True)
class VideoAsset:
    source_url: str
    video_id: str
    title: str
    path: Path
    duration_seconds: float | None = None
    width: int | None = None
    height: int | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["path"] = str(self.path)
        return payload


@dataclass
class ClipCandidate:
    id: str
    start: float
    end: float
    text: str
    score: float = 0.0
    reasons: list[str] = field(default_factory=list)
    title: str = ""
    caption: str = ""
    hashtags: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RenderedClip:
    candidate: ClipCandidate
    video_path: Path
    subtitle_path: Path
    metadata_path: Path
    upload_text_path: Path | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = {
            "candidate": self.candidate.to_dict(),
            "video_path": str(self.video_path),
            "subtitle_path": str(self.subtitle_path),
            "metadata_path": str(self.metadata_path),
        }
        if self.upload_text_path is not None:
            payload["upload_text_path"] = str(self.upload_text_path)
        return payload


@dataclass(frozen=True)
class PipelineResult:
    run_dir: Path
    video: VideoAsset
    transcript_path: Path
    clips: list[RenderedClip]
    selected_candidates: list[ClipCandidate]

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_dir": str(self.run_dir),
            "video": self.video.to_dict(),
            "transcript_path": str(self.transcript_path),
            "selected_candidates": [candidate.to_dict() for candidate in self.selected_candidates],
            "clips": [clip.to_dict() for clip in self.clips],
        }
