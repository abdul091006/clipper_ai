from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from clipper_ai.config import ClipSelectionConfig
from clipper_ai.models import ClipCandidate, Transcript, TranscriptSegment, WordTimestamp
from clipper_ai.scoring import (
    CandidateGenerator,
    ClipSelector,
    GeminiMetadataEnhancer,
    HeuristicViralScorer,
    extract_gemini_text,
    transcript_to_units,
)


class FakeLLMEnhancer:
    def enhance(
        self,
        candidates: list[ClipCandidate],
        min_score: float,
        max_selected_clips: int | None,
    ) -> list[ClipCandidate]:
        if not candidates:
            return []
        selected = candidates[0]
        selected.score = 92
        selected.title = "Plot twist yang bikin penasaran"
        selected.caption = "Momen ini punya konflik dan reveal yang kuat."
        selected.metadata["llm_selected"] = True
        selected.metadata["llm_model"] = "fake"
        selected.reasons = ["Konflik/reveal cukup kuat untuk short-form."]
        return [selected]


class FakeGeminiMetadataEnhancer(GeminiMetadataEnhancer):
    def __init__(self) -> None:
        super().__init__(model="gemini-test", api_key="test-key")

    def _generate_json(self, request_body: dict[str, object]) -> str:
        return json.dumps(
            {
                "clips": [
                    {
                        "id": "weak",
                        "score": 100,
                        "reason": "Gemini thinks this is perfect.",
                        "title": "Weak clip",
                        "caption": "Caption",
                        "hashtags": ["shorts", "viral"],
                    }
                ]
            }
        )


class FakeGenerator:
    def __init__(self, candidates: list[ClipCandidate]) -> None:
        self.candidates = candidates

    def generate(self, transcript: Transcript) -> list[ClipCandidate]:
        return list(self.candidates)


class PassthroughScorer:
    def score(self, candidate: ClipCandidate) -> ClipCandidate:
        return candidate


def publishable_features() -> dict[str, float | int]:
    return {
        "hook_score": 0.82,
        "standalone_score": 0.92,
        "tension_score": 0.64,
        "novelty_score": 0.58,
        "emotion_score": 0.2,
        "contrast_score": 0.61,
        "payoff_score": 0.32,
        "action_score": 0.2,
        "specificity_score": 0.55,
        "arc_score": 0.7,
        "retention_score": 0.72,
        "insight_score": 0.5,
        "completion_score": 0.72,
        "whole_clip_score": 0.72,
        "information_score": 0.58,
        "entertainment_score": 0.2,
        "story_score": 0.42,
        "energy_score": 0.46,
        "coherence_score": 0.72,
        "signal_count": 4,
        "filler_penalty": 0.0,
        "context_penalty": 0.0,
        "generic_penalty": 0.0,
        "boredom_penalty": 0.0,
    }


class ClipSelectorTest(unittest.TestCase):
    def test_extracts_text_from_gemini_response(self) -> None:
        text = extract_gemini_text(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": '{"clips":[]}'},
                            ]
                        }
                    }
                ]
            }
        )

        self.assertEqual(text, '{"clips":[]}')

    def test_gemini_score_cannot_override_weak_heuristic_score_to_100(self) -> None:
        candidate = ClipCandidate(
            id="weak",
            start=0,
            end=30,
            text=(
                "Hari ini kita ngobrol santai tentang update umum. Ada beberapa hal "
                "yang mungkin bisa dibahas nanti dan penjelasannya masih berlanjut"
            ),
            score=54,
        )

        enhanced = FakeGeminiMetadataEnhancer().enhance(
            [candidate],
            min_score=82,
            max_selected_clips=None,
        )

        self.assertEqual(len(enhanced), 1)
        self.assertEqual(enhanced[0].metadata["llm_score"], 100)
        self.assertEqual(enhanced[0].score, 62)

    def test_transcript_units_use_word_timestamps_when_available(self) -> None:
        transcript = Transcript(
            video_id="timing",
            language="id",
            duration_seconds=12,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0,
                    end=12,
                    text=(
                        "Pertama mulai sekarang dengan jelas. "
                        "Kedua mulai nanti dengan tepat."
                    ),
                    words=[
                        WordTimestamp("Pertama", 1.0, 1.8),
                        WordTimestamp("mulai", 1.9, 2.6),
                        WordTimestamp("sekarang", 2.7, 3.2),
                        WordTimestamp("dengan", 3.25, 3.7),
                        WordTimestamp("jelas.", 3.75, 4.2),
                        WordTimestamp("Kedua", 7.0, 7.8),
                        WordTimestamp("mulai", 7.9, 8.6),
                        WordTimestamp("nanti", 8.7, 9.2),
                        WordTimestamp("dengan", 9.25, 9.7),
                        WordTimestamp("tepat.", 9.75, 10.2),
                    ],
                )
            ],
        )

        units = transcript_to_units(transcript)

        self.assertEqual(len(units), 2)
        self.assertEqual(units[0].start, 1.0)
        self.assertEqual(units[0].end, 4.2)
        self.assertEqual(units[1].start, 7.0)
        self.assertEqual(units[1].end, 10.2)

    def test_selects_high_hook_candidate(self) -> None:
        transcript = Transcript(
            video_id="test",
            language="id",
            duration_seconds=90,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0,
                    end=22,
                    text=(
                        "Kenapa banyak orang gagal pakai AI? Masalahnya bukan tools-nya, "
                        "tapi cara mereka memberi instruksi yang terlalu umum."
                    ),
                ),
                TranscriptSegment(
                    id=1,
                    start=22,
                    end=45,
                    text=(
                        "Jadi kalau kamu ingin hasil yang bagus, kasih konteks, batasan, "
                        "dan contoh output yang kamu mau."
                    ),
                ),
                TranscriptSegment(
                    id=2,
                    start=45,
                    end=70,
                    text=(
                        "Hari ini kita lanjut ngobrol santai tentang workflow dan beberapa "
                        "catatan kecil dari eksperimen kemarin."
                    ),
                ),
            ],
        )

        selector = ClipSelector(
            ClipSelectionConfig(
                min_duration_seconds=18,
                max_duration_seconds=50,
                min_viral_score=55,
                max_selected_clips=2,
            )
        )

        clips = selector.select(transcript)

        self.assertGreaterEqual(len(clips), 1)
        self.assertIn("AI", clips[0].text)
        self.assertGreater(clips[0].score, 40)
        self.assertTrue(clips[0].title)

    def test_candidate_extends_until_discussion_payoff_under_limit(self) -> None:
        transcript = Transcript(
            video_id="complete-topic",
            language="id",
            duration_seconds=130,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0,
                    end=32,
                    text=(
                        "Kenapa banyak orang gagal konsisten bikin konten? Masalahnya "
                        "bukan ide mereka habis, tapi mereka mulai dari topik yang terlalu aman."
                    ),
                ),
                TranscriptSegment(
                    id=1,
                    start=32,
                    end=74,
                    text=(
                        "Waktu opening terlalu datar, penonton tidak merasa ada risiko apa pun, "
                        "jadi mereka scroll sebelum contoh terbaiknya muncul."
                    ),
                ),
                TranscriptSegment(
                    id=2,
                    start=74,
                    end=108,
                    text=(
                        "Makanya mulai dari konflik paling mahal dulu, baru tutup dengan contoh "
                        "solusi yang bisa langsung dicoba."
                    ),
                ),
            ],
        )

        candidates = CandidateGenerator(
            ClipSelectionConfig(min_duration_seconds=18, max_duration_seconds=150)
        ).generate(transcript)

        self.assertTrue(any(candidate.end >= 108 for candidate in candidates))
        self.assertTrue(all(candidate.duration <= 150 for candidate in candidates))

    def test_candidate_starts_on_actual_hook_not_context_setup(self) -> None:
        transcript = Transcript(
            video_id="native-hook",
            language="id",
            duration_seconds=90,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0,
                    end=18,
                    text=(
                        "Sebelum masuk ke contoh utama, ada sedikit latar belakang dari "
                        "eksperimen minggu kemarin."
                    ),
                ),
                TranscriptSegment(
                    id=1,
                    start=18,
                    end=48,
                    text=(
                        "Kenapa strategi ini gagal padahal idenya bagus? Masalahnya "
                        "bukan di topik, tapi di opening yang terlalu aman."
                    ),
                ),
                TranscriptSegment(
                    id=2,
                    start=48,
                    end=76,
                    text=(
                        "Makanya mulai dari konflik paling mahal dulu, lalu tutup dengan "
                        "contoh solusi yang bisa langsung dicoba."
                    ),
                ),
            ],
        )

        clips = ClipSelector(
            ClipSelectionConfig(
                min_duration_seconds=18,
                max_duration_seconds=90,
                min_viral_score=60,
                max_selected_clips=0,
                max_clips_per_hour=0,
            )
        ).select(transcript)

        self.assertGreaterEqual(len(clips), 1)
        self.assertTrue(all(clip.start >= 18 for clip in clips))
        self.assertTrue(all(clip.text.startswith("Kenapa strategi ini gagal") for clip in clips))

    def test_candidate_rejects_context_setup_even_if_later_moment_is_strong(self) -> None:
        transcript = Transcript(
            video_id="context-before-strong-moment",
            language="id",
            duration_seconds=90,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0,
                    end=18,
                    text=(
                        "Eksperimen minggu kemarin awalnya terlihat normal, semua metrik "
                        "naik pelan dan tim merasa aman."
                    ),
                ),
                TranscriptSegment(
                    id=1,
                    start=18,
                    end=48,
                    text=(
                        "Ternyata 80 persen hasilnya palsu karena satu asumsi kecil salah. "
                        "Masalahnya baru ketahuan saat datanya dibandingkan ulang."
                    ),
                ),
                TranscriptSegment(
                    id=2,
                    start=48,
                    end=76,
                    text=(
                        "Makanya validasi contoh paling ekstrem dulu, baru percaya angka "
                        "rata-rata yang terlihat aman."
                    ),
                ),
            ],
        )

        clips = ClipSelector(
            ClipSelectionConfig(
                min_duration_seconds=18,
                max_duration_seconds=90,
                min_viral_score=60,
                max_selected_clips=0,
                max_clips_per_hour=0,
            )
        ).select(transcript)

        self.assertGreaterEqual(len(clips), 1)
        self.assertTrue(all(clip.start >= 18 for clip in clips))
        self.assertTrue(all("80 persen" in clip.text for clip in clips))

    def test_candidate_rejects_topic_that_needs_more_than_two_thirty(self) -> None:
        transcript = Transcript(
            video_id="too-long-topic",
            language="id",
            duration_seconds=180,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0,
                    end=55,
                    text=(
                        "Kenapa strategi ini sering gagal? Masalahnya dimulai dari asumsi "
                        "yang salah dan efeknya baru kelihatan setelah beberapa tahap."
                    ),
                ),
                TranscriptSegment(
                    id=1,
                    start=55,
                    end=145,
                    text=(
                        "Bagian tengahnya masih menjelaskan konteks panjang, contoh pertama, "
                        "contoh kedua, dan alasan kenapa keputusan itu belum bisa disimpulkan karena"
                    ),
                ),
                TranscriptSegment(
                    id=2,
                    start=145,
                    end=172,
                    text=(
                        "Makanya kesimpulannya baru jelas di sini, tetapi total pembahasannya "
                        "sudah terlalu panjang untuk dijadikan short."
                    ),
                ),
            ],
        )

        candidates = CandidateGenerator(
            ClipSelectionConfig(min_duration_seconds=18, max_duration_seconds=150)
        ).generate(transcript)

        self.assertFalse(any(candidate.start == 0 and candidate.end >= 172 for candidate in candidates))

    def test_scores_hook_tension_payoff_above_contextual_filler(self) -> None:
        scorer = HeuristicViralScorer()
        strong = scorer.score(
            ClipCandidate(
                id="c001",
                start=0,
                end=34,
                text=(
                    "Kenapa banyak creator gagal bikin konten viral? Masalahnya bukan "
                    "kameranya, tapi opening mereka terlalu lama. Jadi kalau mau retention "
                    "naik, buka dengan konflik dulu, baru kasih solusinya."
                ),
            )
        )
        weak = scorer.score(
            ClipCandidate(
                id="c002",
                start=40,
                end=74,
                text=(
                    "Nah jadi tadi kita sudah bahas bagian sebelumnya dan sekarang aku akan "
                    "lanjut sedikit ya. Eee sebenarnya ini cuma tambahan kecil dari obrolan "
                    "yang kemarin."
                ),
            )
        )

        self.assertGreater(strong.score, weak.score + 20)
        self.assertLess(weak.metadata["heuristic"]["standalone_score"], 0.8)

    def test_does_not_force_output_when_no_moment_is_strong(self) -> None:
        transcript = Transcript(
            video_id="test",
            language="id",
            duration_seconds=80,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0,
                    end=26,
                    text=(
                        "Hari ini kita ngobrol santai tentang beberapa catatan kecil dari "
                        "minggu kemarin dan beberapa update umum yang belum terlalu penting."
                    ),
                ),
                TranscriptSegment(
                    id=1,
                    start=26,
                    end=55,
                    text=(
                        "Nah kemudian ada beberapa hal lain yang mungkin bisa dibahas nanti, "
                        "tetapi sekarang aku cuma lanjut menjelaskan konteks secara pelan."
                    ),
                ),
            ],
        )

        selector = ClipSelector(
            ClipSelectionConfig(
                min_duration_seconds=18,
                max_duration_seconds=50,
                min_viral_score=68,
                max_selected_clips=8,
            )
        )

        self.assertEqual(selector.select(transcript), [])

    def test_selects_only_standout_moments_not_generic_explanations(self) -> None:
        transcript = Transcript(
            video_id="test",
            language="id",
            duration_seconds=150,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0,
                    end=32,
                    text=(
                        "Hari ini kita akan bahas cara membuat konten dengan lebih rapi. "
                        "Ada beberapa hal yang bisa kamu siapkan seperti kamera, lampu, "
                        "dan catatan kecil supaya prosesnya lebih mudah."
                    ),
                ),
                TranscriptSegment(
                    id=1,
                    start=32,
                    end=66,
                    text=(
                        "Nah kemudian kita lanjut ke workflow editing yang biasa dipakai. "
                        "Pertama import file, lalu rapikan folder, setelah itu pilih bagian "
                        "yang ingin dipakai."
                    ),
                ),
                TranscriptSegment(
                    id=2,
                    start=66,
                    end=98,
                    text=(
                        "Kenapa 90 persen video edukasi gagal ditonton sampai selesai? "
                        "Masalahnya bukan topiknya, tapi opening-nya langsung menjelaskan "
                        "tanpa konflik. Ternyata orang bertahan kalau kamu buka dengan "
                        "kesalahan besar, lalu kasih contoh solusinya di akhir."
                    ),
                ),
                TranscriptSegment(
                    id=3,
                    start=98,
                    end=128,
                    text=(
                        "Jadi intinya, jangan mulai dari definisi. Mulai dari problem yang "
                        "bikin orang merasa rugi kalau skip, baru tunjukkan langkah praktisnya."
                    ),
                ),
            ],
        )

        selector = ClipSelector(
            ClipSelectionConfig(
                min_duration_seconds=18,
                max_duration_seconds=62,
                min_viral_score=76,
                max_selected_clips=6,
            )
        )

        clips = selector.select(transcript)

        self.assertEqual(len(clips), 1)
        self.assertIn("90 persen", clips[0].text)
        self.assertNotIn("Hari ini kita akan bahas", clips[0].text)

    def test_rejects_generic_tutorial_even_with_action_words(self) -> None:
        scorer = HeuristicViralScorer()
        generic = scorer.score(
            ClipCandidate(
                id="c001",
                start=0,
                end=34,
                text=(
                    "Hari ini kita akan bahas cara edit video yang lebih rapi. Pertama "
                    "siapkan folder, kedua import file, kemudian pilih footage, lalu export "
                    "hasilnya dengan setting yang sesuai."
                ),
            )
        )

        self.assertLess(generic.score, 76)

    def test_keyword_soup_without_meaning_cannot_score_above_80(self) -> None:
        scorer = HeuristicViralScorer()
        keyword_soup = scorer.score(
            ClipCandidate(
                id="keyword-soup",
                start=0,
                end=30,
                text=(
                    "Kenapa ini penting dan rahasia? Ternyata masalahnya gagal parah. "
                    "Banyak orang salah dan rugi besar. Jadi intinya ini penting banget."
                ),
            )
        )

        features = keyword_soup.metadata["heuristic"]
        self.assertLess(keyword_soup.score, 80)
        self.assertLess(features["whole_clip_score"], 0.62)

    def test_whole_clip_meaning_beats_clickbait_keywords(self) -> None:
        scorer = HeuristicViralScorer()
        meaningful = scorer.score(
            ClipCandidate(
                id="meaningful",
                start=0,
                end=52,
                text=(
                    "Kenapa retention video edukasi sering jatuh setelah lima detik? "
                    "Contohnya, creator langsung memberi definisi, padahal penonton belum "
                    "merasa punya masalah. Data yang paling berguna justru ada di drop "
                    "pertama: kalau opening dimulai dari risiko yang nyata, penonton punya "
                    "alasan untuk bertahan. Makanya mulai dari konflik spesifik, baru tutup "
                    "dengan solusi yang bisa langsung dicoba."
                ),
            )
        )
        keyword_soup = scorer.score(
            ClipCandidate(
                id="keyword-soup",
                start=70,
                end=100,
                text=(
                    "Kenapa ini penting dan rahasia? Ternyata masalahnya gagal parah. "
                    "Banyak orang salah dan rugi besar. Jadi intinya ini penting banget."
                ),
            )
        )

        self.assertGreater(meaningful.score, keyword_soup.score + 10)
        self.assertGreaterEqual(meaningful.metadata["heuristic"]["whole_clip_score"], 0.62)

    def test_story_twist_moment_can_pass_heuristic_gate(self) -> None:
        transcript = Transcript(
            video_id="story",
            language="id",
            duration_seconds=80,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0,
                    end=30,
                    text=(
                        "Tiba-tiba rahasianya terungkap di depan semua orang. Dia kira "
                        "musuhnya sudah kalah, tapi ternyata boss terakhir masih hidup dan "
                        "langsung menyerang dari belakang."
                    ),
                ),
                TranscriptSegment(
                    id=1,
                    start=30,
                    end=55,
                    text=(
                        "Akhirnya dia harus memilih kabur atau bertarung, dan keputusan itu "
                        "mengubah hasil pertarungan sampai semua orang kaget."
                    ),
                ),
            ],
        )

        selector = ClipSelector(
            ClipSelectionConfig(
                min_duration_seconds=18,
                max_duration_seconds=58,
                min_viral_score=70,
                max_selected_clips=4,
            )
        )

        clips = selector.select(transcript)

        self.assertGreaterEqual(len(clips), 1)
        self.assertIn("rahasianya", clips[0].text)

    def test_outputs_multiple_non_overlapping_clips_above_score_floor(self) -> None:
        transcript = Transcript(
            video_id="long",
            language="id",
            duration_seconds=220,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0,
                    end=34,
                    text=(
                        "Kenapa banyak creator gagal viral padahal idenya bagus? "
                        "Masalahnya opening mereka terlalu aman, jadi penonton skip sebelum "
                        "masuk ke konflik utama."
                    ),
                ),
                TranscriptSegment(
                    id=1,
                    start=34,
                    end=58,
                    text=(
                        "Jadi hasilnya berubah total saat opening dimulai dari problem yang "
                        "bikin orang merasa rugi kalau melewatkan bagian berikutnya."
                    ),
                ),
                TranscriptSegment(
                    id=2,
                    start=80,
                    end=112,
                    text=(
                        "Tiba-tiba rahasianya terungkap. Dia kira musuhnya sudah kalah, "
                        "tapi ternyata boss terakhir masih hidup dan langsung menyerang."
                    ),
                ),
                TranscriptSegment(
                    id=3,
                    start=112,
                    end=138,
                    text=(
                        "Akhirnya dia harus memilih kabur atau bertarung, dan keputusan itu "
                        "mengubah hasil pertarungan sampai semua orang kaget."
                    ),
                ),
                TranscriptSegment(
                    id=4,
                    start=160,
                    end=190,
                    text=(
                        "Jangan mulai presentasi dari definisi. Kesalahan ini bikin 80 persen "
                        "penonton langsung bosan dan rugi, padahal ternyata ada cara cepat "
                        "untuk membuat mereka penasaran."
                    ),
                ),
                TranscriptSegment(
                    id=5,
                    start=190,
                    end=215,
                    text=(
                        "Makanya buka dengan risiko terbesar dulu, lalu tutup dengan contoh "
                        "solusi yang hasilnya bisa langsung dicoba."
                    ),
                ),
            ],
        )

        selector = ClipSelector(
            ClipSelectionConfig(
                min_duration_seconds=18,
                max_duration_seconds=62,
                min_viral_score=60,
                max_selected_clips=10,
                max_clips_per_hour=100,
            )
        )

        clips = selector.select(transcript)

        self.assertGreaterEqual(len(clips), 3)
        self.assertTrue(all(clip.score > 60 for clip in clips))

    def test_score_above_threshold_still_needs_publishable_quality(self) -> None:
        def candidate(
            candidate_id: str,
            start: float,
            score: float,
            *,
            publishable: bool,
        ) -> ClipCandidate:
            metadata = {"heuristic": publishable_features()} if publishable else {}
            return ClipCandidate(
                id=candidate_id,
                start=start,
                end=start + 24,
                text=(
                    "Kenapa momen ini penting? Ada konflik, twist, dan insight yang jelas. "
                    "Jadi intinya keputusan ini mengubah hasil akhirnya."
                ),
                score=score,
                metadata={
                    **metadata,
                    "complete_discussion": publishable,
                    "end_reason": "payoff" if publishable else "",
                },
            )

        candidates = [
            candidate("weak-1", 0, 76, publishable=False),
            candidate("weak-2", 40, 75, publishable=False),
            candidate("good-1", 80, 74, publishable=True),
            candidate("good-2", 120, 73, publishable=True),
            candidate("good-3", 160, 72, publishable=True),
        ]
        selector = ClipSelector(
            ClipSelectionConfig(
                min_duration_seconds=18,
                max_duration_seconds=58,
                min_viral_score=60,
                max_selected_clips=2,
                max_clips_per_hour=100,
                preselect_multiplier=3,
            ),
            scorer=PassthroughScorer(),
        )
        selector.generator = FakeGenerator(candidates)
        transcript = Transcript(video_id="manual", language="id", duration_seconds=220, segments=[])

        clips = selector.select(transcript)

        self.assertEqual([clip.id for clip in clips], ["good-1", "good-2"])

    def test_one_hour_video_is_not_count_capped_when_all_clips_are_publishable(self) -> None:
        candidates = [
            ClipCandidate(
                id=f"good-{index}",
                start=index * 180,
                end=index * 180 + 45,
                text=(
                    "Kenapa bagian ini penting untuk ditonton? Ada konflik, insight, "
                    "dan contoh yang jelas. Jadi intinya momen ini punya payoff yang selesai."
                ),
                score=92 - index * 0.2,
                metadata={
                    "heuristic": publishable_features(),
                    "complete_discussion": True,
                    "end_reason": "payoff",
                },
            )
            for index in range(20)
        ]
        selector = ClipSelector(
            ClipSelectionConfig(
                min_duration_seconds=18,
                max_duration_seconds=150,
                min_viral_score=82,
                max_selected_clips=0,
                max_clips_per_hour=0,
            ),
            scorer=PassthroughScorer(),
        )
        selector.generator = FakeGenerator(candidates)

        clips = selector.select(
            Transcript(video_id="manual", language="id", duration_seconds=3600, segments=[])
        )

        self.assertEqual(len(clips), 20)

    def test_rejects_contextual_opening_even_with_high_score(self) -> None:
        candidate = ClipCandidate(
            id="contextual",
            start=0,
            end=42,
            text=(
                "Di situ aku mulai mikir lagi tentang hal ini. Ada konflik dan insight "
                "yang sebenarnya menarik. Jadi intinya hasilnya memang berubah."
            ),
            score=94,
            metadata={
                "heuristic": publishable_features(),
                "complete_discussion": True,
                "end_reason": "payoff",
            },
        )
        selector = ClipSelector(
            ClipSelectionConfig(min_viral_score=82, max_clips_per_hour=100),
            scorer=PassthroughScorer(),
        )
        selector.generator = FakeGenerator([candidate])

        clips = selector.select(
            Transcript(video_id="manual", language="id", duration_seconds=120, segments=[])
        )

        self.assertEqual(clips, [])

    def test_rejects_non_hook_opening_even_with_high_score(self) -> None:
        candidate = ClipCandidate(
            id="plain-start",
            start=0,
            end=42,
            text=(
                "Strategi konten ini punya contoh yang cukup jelas. Ada konflik, "
                "insight, dan payoff yang selesai. Jadi intinya hasilnya bisa dicoba."
            ),
            score=94,
            metadata={
                "heuristic": publishable_features(),
                "complete_discussion": True,
                "end_reason": "payoff",
            },
        )
        selector = ClipSelector(
            ClipSelectionConfig(min_viral_score=82, max_clips_per_hour=100),
            scorer=PassthroughScorer(),
        )
        selector.generator = FakeGenerator([candidate])

        clips = selector.select(
            Transcript(video_id="manual", language="id", duration_seconds=120, segments=[])
        )

        self.assertEqual(clips, [])

    def test_rejects_incomplete_explanation_even_with_high_score(self) -> None:
        candidate = ClipCandidate(
            id="incomplete",
            start=0,
            end=60,
            text=(
                "Kenapa strategi ini sering gagal? Masalahnya ada di asumsi awal "
                "yang salah dan efeknya baru kelihatan ketika proses berikutnya dimulai"
            ),
            score=95,
            metadata={
                "heuristic": publishable_features(),
                "complete_discussion": True,
                "end_reason": "pause",
            },
        )
        selector = ClipSelector(
            ClipSelectionConfig(min_viral_score=82, max_clips_per_hour=100),
            scorer=PassthroughScorer(),
        )
        selector.generator = FakeGenerator([candidate])

        clips = selector.select(
            Transcript(video_id="manual", language="id", duration_seconds=120, segments=[])
        )

        self.assertEqual(clips, [])

    def test_llm_does_not_hide_other_heuristic_clips_above_threshold(self) -> None:
        candidates = [
            ClipCandidate(
                id="good-1",
                start=0,
                end=24,
                text=(
                    "Kenapa momen ini penting? Ada konflik, twist, dan insight yang jelas. "
                    "Jadi intinya keputusan ini mengubah hasil akhirnya."
                ),
                score=74,
                metadata={
                    "heuristic": publishable_features(),
                    "complete_discussion": True,
                    "end_reason": "payoff",
                },
            ),
            ClipCandidate(
                id="good-2",
                start=40,
                end=64,
                text=(
                    "Ternyata ada rahasia baru yang bikin orang penasaran sampai akhir. "
                    "Makanya reveal ini terasa penting untuk ditonton."
                ),
                score=73,
                metadata={
                    "heuristic": publishable_features(),
                    "complete_discussion": True,
                    "end_reason": "payoff",
                },
            ),
            ClipCandidate(
                id="good-3",
                start=82,
                end=108,
                text=(
                    "Jangan lewatkan keputusan ini karena hasil akhirnya benar-benar berubah. "
                    "Jadi payoff-nya jelas dan tidak menggantung."
                ),
                score=72,
                metadata={
                    "heuristic": publishable_features(),
                    "complete_discussion": True,
                    "end_reason": "payoff",
                },
            ),
        ]
        selector = ClipSelector(
            ClipSelectionConfig(
                min_duration_seconds=18,
                max_duration_seconds=58,
                min_viral_score=60,
                max_selected_clips=10,
                max_clips_per_hour=100,
            ),
            scorer=PassthroughScorer(),
            llm_enhancer=FakeLLMEnhancer(),
        )
        selector.generator = FakeGenerator(candidates)
        transcript = Transcript(video_id="manual", language="id", duration_seconds=130, segments=[])

        clips = selector.select(transcript)

        self.assertGreaterEqual(len(clips), 3)
        self.assertEqual({clip.id for clip in clips}, {"good-1", "good-2", "good-3"})

    def test_llm_selected_clip_still_needs_publishable_quality(self) -> None:
        transcript = Transcript(
            video_id="story",
            language="id",
            duration_seconds=70,
            segments=[
                TranscriptSegment(
                    id=0,
                    start=0,
                    end=34,
                    text=(
                        "Tiba-tiba karakter utama melihat sesuatu yang tidak pernah dia duga. "
                        "Semua orang diam, lalu satu keputusan kecil membuat "
                        "situasinya berubah total."
                    ),
                ),
                TranscriptSegment(
                    id=1,
                    start=34,
                    end=60,
                    text=(
                        "Bagian akhirnya memperlihatkan konsekuensi dari pilihan itu. Jadi "
                        "penonton baru sadar kenapa keputusan sebelumnya penting."
                    ),
                ),
            ],
        )

        selector = ClipSelector(
            ClipSelectionConfig(
                min_duration_seconds=18,
                max_duration_seconds=58,
                min_viral_score=76,
                max_selected_clips=4,
                max_clips_per_hour=100,
            ),
            llm_enhancer=FakeLLMEnhancer(),
        )

        clips = selector.select(transcript)

        self.assertEqual(clips, [])


if __name__ == "__main__":
    unittest.main()
