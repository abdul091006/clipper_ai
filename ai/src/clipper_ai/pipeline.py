from __future__ import annotations

from collections.abc import Callable
import logging
from pathlib import Path

from .config import PipelineConfig
from .downloader import YouTubeDownloader
from .editing.renderer import ClipRenderer
from .models import PipelineResult, RenderedClip
from .scoring import ClipSelector
from .transcription import FasterWhisperTranscriber
from .utils import ensure_dir, now_run_id, slugify, write_json


ProgressReporter = Callable[[int, str], None]
ClipReporter = Callable[[RenderedClip, int, int, Path], None]
logger = logging.getLogger("clipper_ai.pipeline")


class ClipperPipeline:
    def __init__(
        self,
        config: PipelineConfig,
        downloader: YouTubeDownloader | None = None,
        transcriber: FasterWhisperTranscriber | None = None,
        selector: ClipSelector | None = None,
        renderer: ClipRenderer | None = None,
    ) -> None:
        self.config = config
        self.downloader = downloader or YouTubeDownloader()
        self.transcriber = transcriber or FasterWhisperTranscriber(
            model_size=config.whisper_model_size,
            device=config.whisper_device,
            compute_type=config.whisper_compute_type,
        )
        self.selector = selector or ClipSelector(config.selection)
        self.renderer = renderer or ClipRenderer(config.render)

    def run(
        self,
        youtube_url: str,
        render: bool = True,
        progress: ProgressReporter | None = None,
        clip_reporter: ClipReporter | None = None,
        log_context: dict[str, object] | None = None,
    ) -> PipelineResult:
        context = log_context or {}
        self._report(progress, 2, "Menyiapkan workspace", context)
        run_dir = self._create_run_dir()
        logger.info("pipeline workspace ready job_id=%s run_dir=%s", context.get("job_id", "-"), run_dir)
        source_dir = ensure_dir(run_dir / "source")
        clip_dir = ensure_dir(run_dir / "clips")

        self._report(progress, 10, "Mengunduh video YouTube", context)
        video = self.downloader.download(youtube_url, source_dir, log_context=context)
        logger.info(
            "download complete job_id=%s video_id=%s title=%s duration=%s path=%s",
            context.get("job_id", "-"),
            video.video_id,
            video.title,
            video.duration_seconds,
            video.path,
        )

        self._report(progress, 30, "Mentranskripsi audio", context)
        transcript = self.transcriber.transcribe(
            video.path,
            video.video_id,
            progress=lambda audio_end, segment_count: self._report_transcription_progress(
                progress,
                video.duration_seconds,
                audio_end,
                segment_count,
                context,
            ),
        )
        logger.info(
            "transcription complete job_id=%s segments=%s language=%s duration=%s",
            context.get("job_id", "-"),
            len(transcript.segments),
            transcript.language,
            transcript.duration_seconds,
        )

        transcript_path = run_dir / "transcript.json"
        transcript.save(transcript_path)

        self._report(progress, 55, "Mencari momen paling menarik", context)
        candidates = self.selector.select(transcript)
        logger.info(
            "selection complete job_id=%s selected_clips=%s",
            context.get("job_id", "-"),
            len(candidates),
        )
        for index, candidate in enumerate(candidates[:12], start=1):
            logger.info(
                "selected clip job_id=%s rank=%s id=%s score=%.2f start=%.2f end=%.2f title=%s",
                context.get("job_id", "-"),
                index,
                candidate.id,
                candidate.score,
                candidate.start,
                candidate.end,
                candidate.title or "-",
            )
        if not candidates:
            self._report(progress, 86, "Tidak ada momen yang cukup kuat", context)

        rendered_clips = []
        if render and candidates:
            self._report(progress, 68, f"Merender {len(candidates)} clip", context)
            rendered_clips = self.renderer.render_all(
                video,
                transcript,
                candidates,
                clip_dir,
                on_progress=lambda done, total, _: self._report(
                    progress,
                    68 + round((done / max(total, 1)) * 20),
                    f"Merender clip {done}/{total}",
                    context,
                ),
                on_rendered=lambda done, total, clip: self._report_rendered_clip(
                    clip_reporter,
                    clip,
                    done,
                    total,
                    run_dir,
                    context,
                ),
            )
            logger.info(
                "render complete job_id=%s rendered_clips=%s",
                context.get("job_id", "-"),
                len(rendered_clips),
            )
        elif not render:
            self._report(progress, 82, "Render dilewati", context)

        self._report(progress, 92, "Menulis manifest", context)
        result = PipelineResult(
            run_dir=run_dir,
            video=video,
            transcript_path=transcript_path,
            clips=rendered_clips,
            selected_candidates=candidates,
        )
        write_json(run_dir / "manifest.json", result.to_dict())
        logger.info("manifest written job_id=%s path=%s", context.get("job_id", "-"), run_dir / "manifest.json")
        return result

    def _create_run_dir(self) -> Path:
        base_dir = ensure_dir(self.config.work_dir)
        run_dir = base_dir / now_run_id(slugify("clipper"))
        counter = 2
        while run_dir.exists():
            run_dir = base_dir / f"{now_run_id(slugify('clipper'))}-{counter}"
            counter += 1
        return ensure_dir(run_dir)

    @staticmethod
    def _report(
        progress: ProgressReporter | None,
        percent: int,
        stage: str,
        log_context: dict[str, object] | None = None,
    ) -> None:
        bounded_percent = max(0, min(100, percent))
        context = log_context or {}
        logger.info(
            "pipeline progress job_id=%s percent=%s stage=%s",
            context.get("job_id", "-"),
            bounded_percent,
            stage,
        )
        if not progress:
            return
        try:
            progress(bounded_percent, stage)
        except Exception:
            return

    @classmethod
    def _report_transcription_progress(
        cls,
        progress: ProgressReporter | None,
        duration_seconds: float | None,
        audio_end: float | None,
        segment_count: int,
        log_context: dict[str, object] | None = None,
    ) -> None:
        if not duration_seconds or duration_seconds <= 0 or not audio_end:
            cls._report(
                progress,
                31,
                f"Mentranskripsi audio ({segment_count} segmen)",
                log_context,
            )
            return

        transcription_percent = max(0, min(100, round((audio_end / duration_seconds) * 100)))
        progress_percent = 30 + round((transcription_percent / 100) * 20)
        cls._report(
            progress,
            progress_percent,
            f"Mentranskripsi audio {transcription_percent}% ({segment_count} segmen)",
            log_context,
        )

    @staticmethod
    def _report_rendered_clip(
        clip_reporter: ClipReporter | None,
        clip: RenderedClip,
        done: int,
        total: int,
        run_dir: Path,
        log_context: dict[str, object] | None = None,
    ) -> None:
        context = log_context or {}
        logger.info(
            "rendered clip ready job_id=%s done=%s total=%s path=%s",
            context.get("job_id", "-"),
            done,
            total,
            clip.video_path,
        )
        if not clip_reporter:
            return
        try:
            clip_reporter(clip, done, total, run_dir)
        except Exception as exc:
            logger.warning(
                "rendered clip callback failed job_id=%s done=%s total=%s error=%s",
                context.get("job_id", "-"),
                done,
                total,
                exc,
            )
