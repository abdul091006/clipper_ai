from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from clipper_ai.config import SubtitleConfig
from clipper_ai.editing.subtitles import (
    SubtitleChunk,
    approximate_words_for_segment_overlap,
    ass_escape,
    clamp_chunks,
    collect_words_for_clip,
    write_ass_subtitles,
)
from clipper_ai.models import ClipCandidate, Transcript, TranscriptSegment, WordTimestamp


class SubtitleWriterTest(unittest.TestCase):
    def test_writes_ass_subtitle_file(self) -> None:
        transcript = Transcript(
            video_id="test",
            language="id",
            duration_seconds=10,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0,
                    end=5,
                    text="Kenapa AI ini penting untuk kreator?",
                    words=[
                        WordTimestamp("Kenapa", 0.0, 0.5),
                        WordTimestamp("AI", 0.5, 0.8),
                        WordTimestamp("ini", 0.8, 1.0),
                        WordTimestamp("penting", 1.0, 1.5),
                        WordTimestamp("untuk", 1.5, 1.8),
                        WordTimestamp("kreator?", 1.8, 2.4),
                    ],
                )
            ],
        )
        candidate = ClipCandidate(
            id="c001",
            start=0,
            end=5,
            text="Kenapa AI ini penting untuk kreator?",
            title="Kenapa AI Penting?",
        )

        with TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "clip.ass"
            write_ass_subtitles(path, transcript, candidate, SubtitleConfig())
            content = path.read_text(encoding="utf-8")

        self.assertIn("[V4+ Styles]", content)
        self.assertIn("Dialogue:", content)
        self.assertIn("KENAPA", content)
        self.assertNotIn("\\fscx108", content)
        self.assertNotIn("\\c&H0000D7FF", content)
        self.assertNotIn("Style: Hook", content)
        self.assertNotIn("Hook,,", content)
        self.assertIn("Style: Caption,Arial,62", content)

    def test_ass_escape_preserves_line_breaks(self) -> None:
        self.assertEqual(ass_escape("SATU\\NDUA"), "SATU\\NDUA")

    def test_hook_metadata_does_not_reorder_subtitles(self) -> None:
        transcript = Transcript(
            video_id="test",
            language="id",
            duration_seconds=12,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0,
                    end=12,
                    text="Awal konteks biasa. Ternyata hasilnya palsu.",
                    words=[
                        WordTimestamp("Awal", 0.0, 0.4),
                        WordTimestamp("konteks", 0.5, 1.0),
                        WordTimestamp("biasa.", 1.1, 1.6),
                        WordTimestamp("Ternyata", 8.0, 8.5),
                        WordTimestamp("hasilnya", 8.6, 9.1),
                        WordTimestamp("palsu.", 9.2, 9.8),
                    ],
                )
            ],
        )
        candidate = ClipCandidate(
            id="c001",
            start=0,
            end=12,
            text="Awal konteks biasa. Ternyata hasilnya palsu.",
            metadata={
                "hook_segment": {
                    "start": 8,
                    "end": 10,
                    "text": "Ternyata hasilnya palsu.",
                }
            },
        )

        with TemporaryDirectory() as temporary_directory:
            path = Path(temporary_directory) / "clip.ass"
            write_ass_subtitles(path, transcript, candidate, SubtitleConfig())
            content = path.read_text(encoding="utf-8")

        self.assertLess(content.find("AWAL"), content.find("TERNYATA"))

    def test_approximate_fallback_only_uses_words_inside_clip_overlap(self) -> None:
        words = approximate_words_for_segment_overlap(
            "awal satu dua tiga empat akhir",
            segment_start=10,
            segment_end=16,
            clip_start=13,
            clip_end=16,
        )

        self.assertEqual([word.word for word in words], ["tiga", "empat", "akhir"])
        self.assertTrue(all(0 <= word.start < word.end <= 3 for word in words))

    def test_collect_words_uses_real_overlap_to_avoid_boundary_mismatch(self) -> None:
        transcript = Transcript(
            video_id="test",
            language="id",
            duration_seconds=5,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0,
                    end=5,
                    text="sebelum masuk keluar",
                    words=[
                        WordTimestamp("sebelum", 0.0, 0.6),
                        WordTimestamp("masuk", 0.7, 1.2),
                        WordTimestamp("keluar", 1.25, 1.8),
                    ],
                )
            ],
        )

        words = collect_words_for_clip(transcript, start=0.65, end=1.55)

        self.assertEqual([word.word for word in words], ["masuk", "keluar"])
        self.assertGreaterEqual(words[0].start, 0)

    def test_collect_words_keeps_boundary_word_with_enough_overlap(self) -> None:
        transcript = Transcript(
            video_id="test",
            language="id",
            duration_seconds=5,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0,
                    end=5,
                    text="awal tengah akhir",
                    words=[
                        WordTimestamp("awal", 0.2, 0.8),
                        WordTimestamp("tengah", 0.95, 1.45),
                        WordTimestamp("akhir", 1.98, 2.4),
                    ],
                )
            ],
        )

        words = collect_words_for_clip(transcript, start=0.72, end=2.05)

        self.assertEqual([word.word for word in words], ["awal", "tengah"])
        self.assertEqual(words[0].start, 0.0)
        self.assertTrue(all(0 <= word.start < word.end <= 1.33 for word in words))

    def test_clamp_chunks_never_extends_past_clip_duration(self) -> None:
        chunks = clamp_chunks(
            [
                SubtitleChunk(start=1.9, end=2.4, words=["akhir"]),
            ],
            duration=2.0,
        )

        self.assertEqual(chunks[0].end, 2.0)


if __name__ == "__main__":
    unittest.main()
