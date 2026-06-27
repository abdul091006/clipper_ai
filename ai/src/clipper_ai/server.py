from __future__ import annotations

from pathlib import Path
import asyncio
import json
import logging
import os
from typing import Literal
import urllib.error
import urllib.request

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from .config import ClipSelectionConfig, PipelineConfig
from .models import RenderedClip
from .pipeline import ClipperPipeline
from .scoring import ClipSelector, GeminiMetadataEnhancer


class ClipRequest(BaseModel):
    job_id: str | None = None
    youtube_url: str = Field(min_length=12)
    scorer: Literal["auto", "heuristic", "llm"] = "auto"
    gemini_model: str = "gemini-3.5-flash"
    progress_callback_url: str | None = None
    progress_callback_token: str | None = None
    artifact_callback_url: str | None = None
    artifact_callback_token: str | None = None


app = FastAPI(title="Clipper AI Service", version="0.1.0")
logger = logging.getLogger("clipper_ai.server")
_clip_semaphore: asyncio.Semaphore | None = None
_clip_semaphore_size = 0


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "llm_provider": "gemini",
        "gemini_configured": "true" if bool(os.getenv("GEMINI_API_KEY")) else "false",
        "default_gemini_model": os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
    }


@app.post("/clip")
async def clip(request: ClipRequest) -> dict[str, object]:
    semaphore = clip_semaphore()
    if semaphore.locked():
        logger.info(
            "ai job waiting for worker job_id=%s max_concurrent_jobs=%s",
            request.job_id or "-",
            _clip_semaphore_size,
        )

    try:
        async with semaphore:
            logger.info(
                "ai job acquired worker job_id=%s max_concurrent_jobs=%s",
                request.job_id or "-",
                _clip_semaphore_size,
            )
            result = await asyncio.to_thread(run_pipeline, request)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc

    manifest = result.to_dict()
    return {
        "run_dir": str(result.run_dir.resolve()),
        "manifest": manifest,
    }


def clip_semaphore() -> asyncio.Semaphore:
    global _clip_semaphore
    global _clip_semaphore_size

    max_jobs = max(1, int_env("AI_MAX_CONCURRENT_JOBS", 1))
    if _clip_semaphore is None or _clip_semaphore_size != max_jobs:
        _clip_semaphore = asyncio.Semaphore(max_jobs)
        _clip_semaphore_size = max_jobs
    return _clip_semaphore


def int_env(name: str, fallback: int) -> int:
    try:
        return int(os.getenv(name, str(fallback)))
    except ValueError:
        return fallback


def run_pipeline(request: ClipRequest):
    logger.info(
        "ai job started job_id=%s scorer=%s url=%s",
        request.job_id or "-",
        request.scorer,
        request.youtube_url,
    )
    selection = ClipSelectionConfig(
        min_viral_score=float(os.getenv("CLIPPER_MIN_VIRAL_SCORE", "82")),
        max_duration_seconds=float(os.getenv("CLIPPER_MAX_CLIP_DURATION_SECONDS", "150")),
        max_selected_clips=int(os.getenv("CLIPPER_MAX_SELECTED_CLIPS", "0")),
        max_clips_per_hour=int(os.getenv("CLIPPER_MAX_CLIPS_PER_HOUR", "0")),
    )
    logger.info(
        "ai selection config job_id=%s min_score=%s max_selected_clips=%s max_clips_per_hour=%s",
        request.job_id or "-",
        selection.min_viral_score,
        selection.max_selected_clips,
        selection.max_clips_per_hour,
    )
    pipeline = ClipperPipeline(
        config=PipelineConfig(
            work_dir=Path(os.getenv("CLIPPER_WORK_DIR", "runs")),
            whisper_model_size=os.getenv("WHISPER_MODEL", "small"),
            whisper_device=os.getenv("WHISPER_DEVICE", "auto"),
            whisper_compute_type=os.getenv("WHISPER_COMPUTE_TYPE", "default"),
            selection=selection,
        ),
        selector=build_selector(request, selection),
    )
    result = pipeline.run(
        request.youtube_url,
        render=True,
        progress=build_progress_reporter(request),
        clip_reporter=build_clip_reporter(request),
        log_context={"job_id": request.job_id or "-"},
    )
    logger.info(
        "ai job completed job_id=%s run_dir=%s selected_clips=%s rendered_clips=%s",
        request.job_id or "-",
        result.run_dir,
        len(result.selected_candidates),
        len(result.clips),
    )
    return result


def build_progress_reporter(request: ClipRequest):
    if not request.progress_callback_url:
        return None

    def report(percent: int, stage: str) -> None:
        logger.info(
            "ai progress job_id=%s percent=%s stage=%s",
            request.job_id or "-",
            percent,
            stage,
        )
        payload = json.dumps({"percent": percent, "stage": stage}).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
        }
        if request.progress_callback_token:
            headers["X-Clipper-Progress-Token"] = request.progress_callback_token

        http_request = urllib.request.Request(
            request.progress_callback_url,
            data=payload,
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(http_request, timeout=2):
                pass
        except (urllib.error.URLError, TimeoutError) as exc:
            logger.warning(
                "ai progress callback failed job_id=%s percent=%s stage=%s error=%s",
                request.job_id or "-",
                percent,
                stage,
                exc,
            )
            return

    return report


def build_clip_reporter(request: ClipRequest):
    if not request.artifact_callback_url:
        return None

    def report(clip: RenderedClip, done: int, total: int, run_dir: Path) -> None:
        logger.info(
            "ai rendered clip callback job_id=%s done=%s total=%s path=%s",
            request.job_id or "-",
            done,
            total,
            clip.video_path,
        )
        payload = json.dumps(
            {
                "run_dir": str(run_dir.resolve()),
                "done": done,
                "total": total,
                "clip": clip.to_dict(),
            },
            ensure_ascii=False,
        ).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        token = request.artifact_callback_token or request.progress_callback_token
        if token:
            headers["X-Clipper-Progress-Token"] = token

        http_request = urllib.request.Request(
            request.artifact_callback_url,
            data=payload,
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(http_request, timeout=120):
                pass
        except (urllib.error.URLError, TimeoutError) as exc:
            logger.warning(
                "ai rendered clip callback failed job_id=%s done=%s total=%s error=%s",
                request.job_id or "-",
                done,
                total,
                exc,
            )

    return report


def build_selector(request: ClipRequest, selection: ClipSelectionConfig) -> ClipSelector:
    has_gemini_key = bool(os.getenv("GEMINI_API_KEY"))
    should_use_llm = request.scorer == "llm" or (request.scorer == "auto" and has_gemini_key)
    logger.info(
        "ai llm config scorer=%s provider=gemini key_present=%s model=%s enabled=%s",
        request.scorer,
        has_gemini_key,
        request.gemini_model,
        should_use_llm,
    )
    if request.scorer == "llm" and not has_gemini_key:
        raise RuntimeError("GEMINI_API_KEY is required when scorer is llm.")

    llm_enhancer = (
        GeminiMetadataEnhancer(model=request.gemini_model)
        if should_use_llm
        else None
    )
    return ClipSelector(config=selection, llm_enhancer=llm_enhancer)


def main() -> int:
    import uvicorn

    logging.basicConfig(
        level=os.getenv("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    uvicorn.run(
        "clipper_ai.server:app",
        host=os.getenv("HOST", "0.0.0.0"),
        port=int(os.getenv("PORT", "8000")),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
