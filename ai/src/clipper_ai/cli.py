from __future__ import annotations

from argparse import ArgumentParser, Namespace
from pathlib import Path
import os

from .config import ClipSelectionConfig, PipelineConfig, RenderConfig, SubtitleConfig
from .models import Transcript
from .pipeline import ClipperPipeline
from .scoring import ClipSelector, GeminiMetadataEnhancer
from .utils import write_json

try:
    from dotenv import load_dotenv
except ImportError:  # Keep the CLI usable before optional dev dependencies are installed.
    def load_dotenv() -> bool:
        return False


def build_parser() -> ArgumentParser:
    parser = ArgumentParser(description="Create edited portrait shorts from a YouTube URL.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Download, transcribe, select, and render clips.")
    run_parser.add_argument("url", help="YouTube video URL.")
    add_common_options(run_parser)
    run_parser.add_argument(
        "--skip-render",
        action="store_true",
        help="Only produce transcript and selected clip metadata.",
    )

    select_parser = subparsers.add_parser(
        "select",
        help="Select viral moments from an existing transcript JSON.",
    )
    select_parser.add_argument("transcript_json", type=Path)
    select_parser.add_argument("--output", type=Path, default=Path("selected_clips.json"))
    add_common_options(select_parser)

    return parser


def add_common_options(parser: ArgumentParser) -> None:
    parser.add_argument("--work-dir", type=Path, default=Path(os.getenv("CLIPPER_WORK_DIR", "runs")))
    parser.add_argument("--min-duration", type=float, default=float(os.getenv("CLIPPER_MIN_DURATION", "16")))
    parser.add_argument("--max-duration", type=float, default=float(os.getenv("CLIPPER_MAX_DURATION", "64")))
    parser.add_argument("--whisper-model", default=os.getenv("WHISPER_MODEL", "small"))
    parser.add_argument("--whisper-device", default="auto")
    parser.add_argument("--whisper-compute-type", default="default")
    parser.add_argument("--width", type=int, default=1080)
    parser.add_argument("--height", type=int, default=1920)
    parser.add_argument("--fps", type=int, default=30)
    parser.add_argument(
        "--scorer",
        choices=["auto", "heuristic", "llm"],
        default="auto",
        help="Use heuristic scoring, LLM-enhanced scoring, or auto-detect from GEMINI_API_KEY.",
    )
    parser.add_argument(
        "--gemini-model",
        dest="gemini_model",
        default=os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
        help="Gemini model used when --scorer llm or auto with GEMINI_API_KEY.",
    )


def main(argv: list[str] | None = None) -> int:
    load_dotenv()
    args = build_parser().parse_args(argv)

    if args.command == "run":
        return run_pipeline(args)
    if args.command == "select":
        return select_from_transcript(args)

    raise ValueError(f"Unsupported command: {args.command}")


def run_pipeline(args: Namespace) -> int:
    pipeline = ClipperPipeline(config=build_pipeline_config(args), selector=build_selector(args))
    result = pipeline.run(args.url, render=not args.skip_render)

    print(f"Done: {result.run_dir}")
    print(f"Selected clips: {len(result.selected_candidates)}")
    for index, candidate in enumerate(result.selected_candidates, start=1):
        print(
            f"{index}. {candidate.start:.1f}s - {candidate.end:.1f}s "
            f"score={candidate.score:.1f} title={candidate.title}"
        )
    return 0


def select_from_transcript(args: Namespace) -> int:
    transcript = Transcript.load(args.transcript_json)
    selector = build_selector(args)
    candidates = selector.select(transcript)
    write_json(args.output, {"clips": [candidate.to_dict() for candidate in candidates]})

    print(f"Done: {args.output}")
    for index, candidate in enumerate(candidates, start=1):
        print(
            f"{index}. {candidate.start:.1f}s - {candidate.end:.1f}s "
            f"score={candidate.score:.1f} title={candidate.title}"
        )
    return 0


def build_pipeline_config(args: Namespace) -> PipelineConfig:
    return PipelineConfig(
        work_dir=args.work_dir,
        whisper_model_size=args.whisper_model,
        whisper_device=args.whisper_device,
        whisper_compute_type=args.whisper_compute_type,
        selection=build_selection_config(args),
        render=RenderConfig(
            width=args.width,
            height=args.height,
            fps=args.fps,
            subtitle=SubtitleConfig(play_res_x=args.width, play_res_y=args.height),
        ),
    )


def build_selection_config(args: Namespace) -> ClipSelectionConfig:
    return ClipSelectionConfig(
        min_duration_seconds=args.min_duration,
        max_duration_seconds=args.max_duration,
        min_viral_score=float(os.getenv("CLIPPER_MIN_VIRAL_SCORE", "82")),
        max_selected_clips=int(os.getenv("CLIPPER_MAX_SELECTED_CLIPS", "0")),
        max_clips_per_hour=int(os.getenv("CLIPPER_MAX_CLIPS_PER_HOUR", "0")),
    )


def build_selector(args: Namespace) -> ClipSelector:
    llm_enhancer = None
    has_gemini_key = bool(os.getenv("GEMINI_API_KEY"))
    should_use_llm = args.scorer == "llm" or (args.scorer == "auto" and has_gemini_key)

    if args.scorer == "llm" and not has_gemini_key:
        raise RuntimeError("GEMINI_API_KEY is required when --scorer llm is used.")

    if should_use_llm:
        llm_enhancer = GeminiMetadataEnhancer(model=args.gemini_model)

    return ClipSelector(config=build_selection_config(args), llm_enhancer=llm_enhancer)


if __name__ == "__main__":
    raise SystemExit(main())
