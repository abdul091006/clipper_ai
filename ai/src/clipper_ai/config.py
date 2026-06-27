from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass(frozen=True)
class ClipSelectionConfig:
    min_duration_seconds: float = 16.0
    max_duration_seconds: float = 150.0
    min_viral_score: float = 82.0
    max_selected_clips: int = 0
    max_clips_per_hour: int = 0
    overlap_threshold: float = 0.36
    preselect_multiplier: int = 10


@dataclass(frozen=True)
class SubtitleConfig:
    max_words_per_caption: int = 3
    max_caption_seconds: float = 1.15
    title_seconds: float = 2.8
    play_res_x: int = 1080
    play_res_y: int = 1920


@dataclass(frozen=True)
class RenderConfig:
    width: int = 1080
    height: int = 1920
    fps: int = 30
    crf: int = 20
    preset: str = "veryfast"
    audio_bitrate: str = "160k"
    enable_loudnorm: bool = True
    enable_motion_zoom: bool = False
    enable_color_grade: bool = True
    enable_progress_bar: bool = True
    subtitle: SubtitleConfig = field(default_factory=SubtitleConfig)


@dataclass(frozen=True)
class PipelineConfig:
    work_dir: Path = Path("runs")
    whisper_model_size: str = "small"
    whisper_device: str = "auto"
    whisper_compute_type: str = "default"
    selection: ClipSelectionConfig = field(default_factory=ClipSelectionConfig)
    render: RenderConfig = field(default_factory=RenderConfig)
