from __future__ import annotations

from collections.abc import Callable
import logging
from pathlib import Path

from ..config import RenderConfig
from ..models import ClipCandidate, RenderedClip, Transcript, VideoAsset
from ..social import apply_upload_package
from ..utils import ensure_dir, slugify, write_json
from .crop import build_portrait_filter, build_safe_portrait_fallback_filter
from .ffmpeg import FFmpegRunner
from .focus import FocusPoint, SpeakerFocusAnalyzer
from .media import MediaInspector, MediaValidationError
from .subtitles import write_ass_subtitles


logger = logging.getLogger("clipper_ai.editing.renderer")


class ClipRenderer:
    def __init__(
        self,
        config: RenderConfig,
        ffmpeg: FFmpegRunner | None = None,
        media_inspector: MediaInspector | None = None,
        focus_analyzer: SpeakerFocusAnalyzer | None = None,
    ) -> None:
        self.config = config
        self.ffmpeg = ffmpeg or FFmpegRunner()
        self.media_inspector = media_inspector or MediaInspector()
        self.focus_analyzer = focus_analyzer or SpeakerFocusAnalyzer()

    def render_all(
        self,
        video: VideoAsset,
        transcript: Transcript,
        candidates: list[ClipCandidate],
        output_dir: Path,
        on_progress: Callable[[int, int, ClipCandidate], None] | None = None,
        on_rendered: Callable[[int, int, RenderedClip], None] | None = None,
    ) -> list[RenderedClip]:
        ensure_dir(output_dir)
        subtitle_dir = ensure_dir(output_dir / "subtitles")
        rendered: list[RenderedClip] = []

        for index, candidate in enumerate(candidates, start=1):
            upload_package = apply_upload_package(candidate)
            basename = f"{index:02d}-{slugify(candidate.title or candidate.id, max_length=48)}"
            output_path = output_dir / f"{basename}.mp4"
            subtitle_path = subtitle_dir / f"{basename}.ass"
            metadata_path = output_dir / f"{basename}.json"
            upload_text_path = output_dir / f"{basename}.txt"

            upload_text_path.write_text(upload_package.text + "\n", encoding="utf-8")
            write_ass_subtitles(subtitle_path, transcript, candidate, self.config.subtitle)
            expected_duration = candidate.duration
            candidate.metadata["rendered_duration"] = round(expected_duration, 3)
            candidate.metadata["render_segments"] = [
                {
                    "role": "main",
                    "source_start": round(candidate.start, 3),
                    "source_end": round(candidate.end, 3),
                    "timeline_start": 0.0,
                    "duration": round(candidate.duration, 3),
                }
            ]
            focus_points = self.focus_analyzer.analyze(
                video.path,
                candidate.start,
                candidate.duration,
                video.width,
                video.height,
            )
            candidate.metadata["speaker_focus"] = [
                {
                    "time": round(point.time, 3),
                    "x": round(point.x, 4),
                    "confidence": round(point.confidence, 4),
                }
                for point in focus_points
            ]
            logger.info(
                "rendering clip index=%s total=%s id=%s score=%s start=%.3f end=%.3f "
                "duration=%.3f rendered_duration=%.3f",
                index,
                len(candidates),
                candidate.id,
                candidate.score,
                candidate.start,
                candidate.end,
                candidate.duration,
                expected_duration,
            )
            self._render_clip(
                video,
                candidate,
                subtitle_path,
                output_path,
                output_dir,
                focus_points=focus_points,
            )
            try:
                media_info = self.media_inspector.validate_rendered_video(
                    output_path,
                    expected_duration,
                )
            except MediaValidationError as exc:
                logger.warning(
                    "rendered clip validation failed, retrying with fallback id=%s path=%s error=%s",
                    candidate.id,
                    output_path,
                    exc,
                )
                self._render_clip(
                    video,
                    candidate,
                    subtitle_path,
                    output_path,
                    output_dir,
                    fallback=True,
                    focus_points=focus_points,
                )
                media_info = self.media_inspector.validate_rendered_video(
                    output_path,
                    expected_duration,
                )
            logger.info(
                "rendered clip validated id=%s path=%s width=%s height=%s duration=%s",
                candidate.id,
                output_path,
                media_info.width,
                media_info.height,
                media_info.duration_seconds,
            )
            write_json(
                metadata_path,
                {
                    "video": video.to_dict(),
                    "candidate": candidate.to_dict(),
                    "upload": upload_package.to_dict(),
                    "upload_text_path": str(upload_text_path),
                    "output_path": str(output_path),
                    "subtitle_path": str(subtitle_path),
                },
            )
            rendered_clip = RenderedClip(
                candidate=candidate,
                video_path=output_path,
                subtitle_path=subtitle_path,
                metadata_path=metadata_path,
                upload_text_path=upload_text_path,
            )
            rendered.append(rendered_clip)
            if on_rendered:
                on_rendered(index, len(candidates), rendered_clip)
            if on_progress:
                on_progress(index, len(candidates), candidate)

        return rendered

    def _render_clip(
        self,
        video: VideoAsset,
        candidate: ClipCandidate,
        subtitle_path: Path,
        output_path: Path,
        cwd: Path,
        fallback: bool = False,
        focus_points: list[FocusPoint] | None = None,
    ) -> None:
        self._render_source_segment(
            video=video,
            start=candidate.start,
            duration=candidate.duration,
            output_path=output_path,
            cwd=cwd,
            fallback=fallback,
            focus_points=focus_points,
            subtitle_path=subtitle_path,
            postprocess=True,
            total_duration=candidate.duration,
        )

    def _render_source_segment(
        self,
        *,
        video: VideoAsset,
        start: float,
        duration: float,
        output_path: Path,
        cwd: Path,
        fallback: bool,
        focus_points: list[FocusPoint] | None,
        subtitle_path: Path | None,
        postprocess: bool,
        total_duration: float,
    ) -> None:
        portrait_filter = (
            build_safe_portrait_fallback_filter(self.config.width, self.config.height)
            if fallback
            else build_portrait_filter(
                self.config.width,
                self.config.height,
                video.width,
                video.height,
                focus_points or [],
            )
        )
        filters = [portrait_filter]
        if postprocess:
            filters.append(self._creative_treatment_filter(total_duration))
            if subtitle_path is not None:
                subtitle_filter_path = subtitle_path.relative_to(cwd).as_posix()
                filters.append(f"ass={subtitle_filter_path}")
        video_filter = ",".join(filters)
        input_seek = max(0.0, start - 2.0)
        accurate_seek = start - input_seek

        args = [
            "-y",
            "-hide_banner",
            "-loglevel",
            "error",
            "-ss",
            f"{input_seek:.3f}",
            "-i",
            str(video.path.resolve()),
            "-ss",
            f"{accurate_seek:.3f}",
            "-map",
            "0:v:0",
            "-map",
            "0:a?",
            "-sn",
            "-dn",
            "-t",
            f"{duration:.3f}",
            "-vf",
            video_filter,
        ]

        if postprocess and self.config.enable_loudnorm:
            args.extend(["-af", "loudnorm=I=-14:TP=-1.5:LRA=11"])

        args.extend(
            [
                "-r",
                str(self.config.fps),
                "-c:v",
                "libx264",
                "-preset",
                self.config.preset,
                "-crf",
                str(self.config.crf),
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                self.config.audio_bitrate,
                "-movflags",
                "+faststart",
                str(output_path.resolve()),
            ]
        )

        self.ffmpeg.run(args, cwd=cwd)

    def _creative_treatment_filter(self, duration: float) -> str:
        filters: list[str] = []

        if self.config.enable_motion_zoom:
            zoom_width = even_int(self.config.width * 1.10)
            zoom_height = even_int(self.config.height * 1.10)
            offset_x = max(0, (zoom_width - self.config.width) // 2)
            offset_y = max(0, (zoom_height - self.config.height) // 2)
            pan_x = max(0, int(offset_x * 0.72))
            pan_y = max(0, int(offset_y * 0.58))
            filters.extend(
                [
                    f"scale={zoom_width}:{zoom_height}",
                    (
                        f"crop={self.config.width}:{self.config.height}:"
                        f"x='{offset_x}+{pan_x}*sin(t*0.75)':"
                        f"y='{offset_y}+{pan_y}*cos(t*0.62)'"
                    ),
                ]
            )

        if self.config.enable_color_grade:
            filters.extend(
                [
                    "eq=contrast=1.08:saturation=1.14:brightness=0.012",
                    "unsharp=5:5:0.55:3:3:0.25",
                    "vignette=PI/7",
                ]
            )

        if self.config.enable_progress_bar:
            safe_duration = max(0.1, duration)
            filters.append(
                "drawbox="
                "x=0:y=0:"
                f"w='iw*min(t/{safe_duration:.3f},1)':"
                "h=10:"
                "color=0xFF6B57@0.95:"
                "t=fill"
            )

        fade_out_start = max(0.0, duration - 0.18)
        filters.extend(
            [
                "fade=t=in:st=0:d=0.12",
                f"fade=t=out:st={fade_out_start:.3f}:d=0.18",
            ]
        )

        return ",".join(filters) if filters else "null"


def even_int(value: float) -> int:
    rounded = int(round(value))
    return rounded if rounded % 2 == 0 else rounded + 1
