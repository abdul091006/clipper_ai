from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from clipper_ai.config import RenderConfig
from clipper_ai.editing.crop import build_portrait_filter
from clipper_ai.editing.focus import FocusPoint, SpeakerFocusAnalyzer
from clipper_ai.editing.renderer import ClipRenderer
from clipper_ai.editing.media import MediaInfo, MediaValidationError
from clipper_ai.models import ClipCandidate, Transcript, TranscriptSegment, VideoAsset


class RecordingFFmpegRunner:
    def __init__(self) -> None:
        self.args: list[str] = []
        self.calls: list[list[str]] = []

    def run(self, args: list[str], cwd: Path | None = None) -> None:
        self.args = args
        self.calls.append(args)


class PassingMediaInspector:
    def validate_rendered_video(self, path: Path, expected_duration: float) -> MediaInfo:
        return MediaInfo(width=1080, height=1920, duration_seconds=expected_duration, has_video=True)


class FlakyBlackMediaInspector:
    def __init__(self) -> None:
        self.calls = 0

    def validate_rendered_video(self, path: Path, expected_duration: float) -> MediaInfo:
        self.calls += 1
        if self.calls == 1:
            raise MediaValidationError("black frame")
        return MediaInfo(width=1080, height=1920, duration_seconds=expected_duration, has_video=True)


class EmptyFocusAnalyzer:
    def analyze(self, *_args: object) -> list[FocusPoint]:
        return []


class RendererFilterTest(unittest.TestCase):
    def test_creative_treatment_filter_contains_short_form_polish(self) -> None:
        renderer = ClipRenderer(RenderConfig())
        video_filter = renderer._creative_treatment_filter(duration=35)

        self.assertIn("eq=contrast=1.08", video_filter)
        self.assertIn("drawbox=", video_filter)
        self.assertIn("fade=t=in", video_filter)

    def test_landscape_portrait_filter_tracks_speaker_focus(self) -> None:
        video_filter = build_portrait_filter(
            1080,
            1920,
            source_width=1920,
            source_height=1080,
            focus_points=[
                FocusPoint(time=0, x=0.28, confidence=0.8),
                FocusPoint(time=4, x=0.72, confidence=0.8),
            ],
        )

        self.assertIn("scale=-2:1920", video_filter)
        self.assertIn("crop=1080:1920", video_filter)
        self.assertIn("if(lt(t,4.000)", video_filter)
        self.assertNotIn("gblur", video_filter)

    def test_focus_analyzer_prefers_face_like_skin_blob(self) -> None:
        width = 120
        height = 68
        frame = bytearray([42, 44, 48] * width * height)
        previous = bytes(frame)

        for y in range(16, 31):
            for x in range(78, 91):
                index = (y * width + x) * 3
                frame[index] = 210
                frame[index + 1] = 154
                frame[index + 2] = 112

        focus_x, confidence = SpeakerFocusAnalyzer._frame_focus(
            bytes(frame),
            previous,
            width,
            height,
            previous_x=0.66,
        )

        self.assertGreater(confidence, 0.2)
        self.assertGreater(focus_x, 0.60)
        self.assertLess(focus_x, 0.80)

    def test_render_uses_accurate_output_seek_for_subtitle_sync(self) -> None:
        runner = RecordingFFmpegRunner()
        renderer = ClipRenderer(
            RenderConfig(enable_loudnorm=False),
            ffmpeg=runner,
            media_inspector=PassingMediaInspector(),
        )

        with TemporaryDirectory() as temporary_directory:
            cwd = Path(temporary_directory)
            source = cwd / "source.mp4"
            subtitle = cwd / "clip.ass"
            output = cwd / "clip.mp4"

            renderer._render_clip(
                VideoAsset(
                    source_url="https://example.com",
                    video_id="v1",
                    title="Video",
                    path=source,
                    width=1920,
                    height=1080,
                ),
                ClipCandidate(id="c001", start=12.345, end=20.0, text="hello"),
                subtitle,
                output,
                cwd,
            )

        first_seek_index = runner.args.index("-ss")
        input_index = runner.args.index("-i")
        second_seek_index = runner.args.index("-ss", input_index)
        self.assertLess(first_seek_index, input_index)
        self.assertGreater(second_seek_index, input_index)
        self.assertIn("0:v:0", runner.args)
        self.assertIn("0:a?", runner.args)
        self.assertIn("10.345", runner.args)
        self.assertIn("2.000", runner.args)

    def test_render_retries_with_safe_portrait_filter_when_output_is_black(self) -> None:
        runner = RecordingFFmpegRunner()
        inspector = FlakyBlackMediaInspector()
        renderer = ClipRenderer(
            RenderConfig(enable_loudnorm=False),
            ffmpeg=runner,
            media_inspector=inspector,
        )

        with TemporaryDirectory() as temporary_directory:
            cwd = Path(temporary_directory)
            source = cwd / "source.mp4"
            source.write_bytes(b"placeholder")

            rendered = renderer.render_all(
                VideoAsset(
                    source_url="https://example.com",
                    video_id="v1",
                    title="Video",
                    path=source,
                    width=1920,
                    height=1080,
                ),
                Transcript(
                    video_id="v1",
                    language="id",
                    duration_seconds=40,
                    segments=[
                        TranscriptSegment(
                            id=0,
                            start=0,
                            end=40,
                            text="Kenapa bagian ini penting? Karena ada konflik dan payoff jelas.",
                        )
                    ],
                ),
                [ClipCandidate(id="c001", start=2, end=24, text="hello", title="clip")],
                cwd / "clips",
            )

            self.assertEqual(len(rendered), 1)
            self.assertEqual(len(runner.calls), 2)
            self.assertIsNotNone(rendered[0].upload_text_path)
            self.assertTrue(rendered[0].upload_text_path.exists())
            self.assertIn("#shorts", rendered[0].upload_text_path.read_text(encoding="utf-8"))
            self.assertIn("upload", rendered[0].candidate.metadata)
            fallback_filter = runner.calls[-1][runner.calls[-1].index("-vf") + 1]
            self.assertIn("force_original_aspect_ratio=decrease", fallback_filter)

    def test_render_ignores_hook_metadata_and_keeps_single_continuous_clip(self) -> None:
        runner = RecordingFFmpegRunner()
        renderer = ClipRenderer(
            RenderConfig(enable_loudnorm=False),
            ffmpeg=runner,
            media_inspector=PassingMediaInspector(),
            focus_analyzer=EmptyFocusAnalyzer(),
        )

        with TemporaryDirectory() as temporary_directory:
            cwd = Path(temporary_directory)
            source = cwd / "source.mp4"
            source.write_bytes(b"placeholder")

            rendered = renderer.render_all(
                VideoAsset(
                    source_url="https://example.com",
                    video_id="v1",
                    title="Video",
                    path=source,
                    width=1920,
                    height=1080,
                ),
                Transcript(
                    video_id="v1",
                    language="id",
                    duration_seconds=20,
                    segments=[
                        TranscriptSegment(
                            id=0,
                            start=0,
                            end=20,
                            text="Awal konteks biasa. Ternyata hasilnya palsu.",
                        )
                    ],
                ),
                [
                    ClipCandidate(
                        id="c001",
                        start=0,
                        end=14,
                        text="Awal konteks biasa. Ternyata hasilnya palsu.",
                        title="clip",
                        metadata={
                            "hook_segment": {
                                "start": 8,
                                "end": 12,
                                "text": "Ternyata hasilnya palsu.",
                            }
                        },
                    )
                ],
                cwd / "clips",
            )

        self.assertEqual(len(rendered), 1)
        self.assertEqual(rendered[0].candidate.metadata["rendered_duration"], 14)
        self.assertEqual(len(runner.calls), 1)
        self.assertFalse(any("-f" in call and "concat" in call for call in runner.calls))


if __name__ == "__main__":
    unittest.main()
