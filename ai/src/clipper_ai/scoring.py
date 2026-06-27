from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from .config import ClipSelectionConfig
from .models import ClipCandidate, Transcript, WordTimestamp
from .utils import clamp


logger = logging.getLogger("clipper_ai.scoring")

HOOK_TERMS = {
    "kenapa",
    "mengapa",
    "ternyata",
    "rahasia",
    "jangan",
    "stop",
    "cara",
    "ini",
    "kalau",
    "pernah",
    "masalahnya",
    "faktanya",
    "bayangin",
    "kesalahan",
    "salah",
    "gagal",
    "bedanya",
    "bongkar",
    "wajib",
    "tips",
    "trik",
    "listen",
    "why",
    "how",
    "secret",
    "mistake",
    "never",
    "watch",
    "truth",
    "wrong",
    "fail",
}

STRONG_HOOK_TERMS = {
    "kenapa",
    "mengapa",
    "ternyata",
    "rahasia",
    "jangan",
    "stop",
    "pernah",
    "masalahnya",
    "faktanya",
    "bayangin",
    "kesalahan",
    "salah",
    "gagal",
    "bedanya",
    "bongkar",
    "wajib",
    "why",
    "how",
    "secret",
    "mistake",
    "never",
    "truth",
    "wrong",
    "fail",
    "twist",
    "plot twist",
    "tiba-tiba",
    "tak disangka",
    "tidak disangka",
    "gak nyangka",
    "nggak nyangka",
    "ketahuan",
    "terungkap",
    "akhirnya",
    "rahasianya",
}

EMOTION_TERMS = {
    "gila",
    "takut",
    "marah",
    "senang",
    "sedih",
    "kaget",
    "shock",
    "aneh",
    "bahaya",
    "viral",
    "kontroversial",
    "parah",
    "penting",
    "harus",
    "panik",
    "menyesal",
    "rugi",
    "mahal",
    "murah",
    "cepat",
    "lambat",
    "terbaik",
    "terburuk",
    "must",
    "crazy",
    "shocking",
    "dangerous",
    "important",
    "love",
    "hate",
    "amazing",
    "expensive",
    "cheap",
    "fast",
    "worst",
    "best",
}

CONTRAST_TERMS = {
    "tapi",
    "tetapi",
    "padahal",
    "bukan",
    "melainkan",
    "ternyata",
    "however",
    "but",
    "actually",
    "instead",
}

PAYOFF_TERMS = {
    "jadi",
    "makanya",
    "intinya",
    "hasilnya",
    "akhirnya",
    "karena itu",
    "solusinya",
    "caranya",
    "tipsnya",
    "pelajarannya",
    "kesimpulannya",
    "jawabannya",
    "that's why",
    "so",
    "therefore",
    "the point",
    "lesson",
    "solution",
    "answer",
}

STRONG_PAYOFF_TERMS = {
    "makanya",
    "intinya",
    "hasilnya",
    "akhirnya",
    "karena itu",
    "solusinya",
    "caranya",
    "tipsnya",
    "pelajarannya",
    "kesimpulannya",
    "jawabannya",
    "baru sadar",
    "that's why",
    "therefore",
    "the point",
    "lesson",
    "solution",
    "answer",
}

TENSION_TERMS = {
    "masalah",
    "problem",
    "salah",
    "gagal",
    "bahaya",
    "resiko",
    "risiko",
    "rugi",
    "mahal",
    "dibenci",
    "ditolak",
    "takut",
    "jangan",
    "stop",
    "never",
    "wrong",
    "fail",
    "danger",
    "risk",
    "expensive",
    "twist",
    "plot twist",
    "terjebak",
    "dikhianati",
    "ketahuan",
    "terungkap",
    "menang",
    "kalah",
    "mati",
    "dibunuh",
    "diserang",
    "bertarung",
    "hancur",
    "kabur",
    "musuh",
    "raja",
    "boss",
    "monster",
    "rahasianya",
    "akhirnya",
    "tiba-tiba",
}

NOVELTY_TERMS = {
    "ternyata",
    "padahal",
    "kebanyakan",
    "banyak orang",
    "tidak sadar",
    "gak sadar",
    "nggak sadar",
    "rahasia",
    "faktanya",
    "anehnya",
    "actually",
    "most people",
    "secret",
    "truth",
    "counterintuitive",
    "tak disangka",
    "tidak disangka",
    "gak nyangka",
    "nggak nyangka",
    "plot twist",
    "berbeda",
    "uniknya",
    "anehnya",
    "baru tahu",
    "pertama kali",
}

ACTION_TERMS = {
    "cara",
    "tips",
    "trik",
    "langkah",
    "pakai",
    "gunakan",
    "ubah",
    "hindari",
    "coba",
    "buat",
    "how",
    "steps",
    "use",
    "avoid",
    "try",
    "make",
}

INFORMATION_TERMS = {
    "contoh",
    "misalnya",
    "framework",
    "rumus",
    "formula",
    "template",
    "data",
    "angka",
    "bukti",
    "alasan",
    "penyebab",
    "efek",
    "dampak",
    "hasil",
    "solusi",
    "strategi",
    "pola",
    "insight",
    "pelajaran",
    "langkah",
    "cara",
    "bedanya",
    "validasi",
    "retention",
    "example",
    "proof",
    "reason",
    "result",
    "solution",
    "strategy",
    "pattern",
    "lesson",
}

HUMOR_TERMS = {
    "wkwk",
    "haha",
    "hehe",
    "lucu",
    "ngakak",
    "ketawa",
    "kocak",
    "receh",
    "bercanda",
    "becanda",
    "jokes",
    "joke",
    "komedi",
    "absurd",
    "lawak",
    "lol",
    "funny",
    "comedy",
}

STORY_TERMS = {
    "awalnya",
    "tiba-tiba",
    "akhirnya",
    "waktu itu",
    "kejadian",
    "karakter",
    "orang",
    "dia",
    "mereka",
    "musuh",
    "boss",
    "rahasia",
    "ketahuan",
    "terungkap",
    "menyerang",
    "bertarung",
    "kabur",
    "memilih",
    "keputusan",
    "konsekuensi",
    "scene",
    "story",
    "character",
    "reveal",
    "choice",
    "consequence",
}

ENERGY_TERMS = {
    "gila",
    "parah",
    "serius",
    "bayangin",
    "langsung",
    "kaget",
    "shock",
    "wow",
    "aneh",
    "bahaya",
    "panik",
    "gokil",
    "crazy",
    "shocking",
    "wild",
}

BORING_TERMS = {
    "beberapa hal",
    "catatan kecil",
    "update umum",
    "ngobrol santai",
    "lanjut sedikit",
    "mungkin bisa",
    "secara umum",
    "kurang lebih",
    "seperti biasa",
    "akan bahas",
    "akan membahas",
    "kita lanjut",
    "kemudian kita",
    "lalu kita",
}

FILLER_TERMS = {
    "eee",
    "eem",
    "emmm",
    "hmm",
    "anu",
    "kayak",
    "gitu",
    "sebenernya",
    "sebenarnya",
    "basically",
    "like",
    "um",
    "uh",
}

GENERIC_PHRASES = {
    "hari ini",
    "kita lanjut",
    "ngobrol santai",
    "catatan kecil",
    "update umum",
    "beberapa hal",
    "akan bahas",
    "akan membahas",
    "langsung aja",
    "sebelumnya",
    "tadi kita",
    "welcome back",
    "in this video",
    "today we",
    "let's talk",
    "jangan lupa subscribe",
    "like dan subscribe",
    "link di deskripsi",
    "di video kali ini",
    "oke teman-teman",
    "oke guys",
    "buat kalian",
    "seperti biasa",
}

WEAK_OPENING_TERMS = {
    "jadi",
    "nah",
    "terus",
    "lalu",
    "kemudian",
    "itu",
    "ini",
    "dia",
    "mereka",
    "sebelumnya",
    "so",
    "then",
    "and",
    "it",
    "they",
}

STOPWORDS = {
    "yang",
    "dan",
    "atau",
    "untuk",
    "dengan",
    "dari",
    "jadi",
    "kalau",
    "kalo",
    "this",
    "that",
    "with",
    "from",
    "have",
    "your",
    "about",
    "you",
    "aku",
    "kamu",
    "kita",
    "mereka",
}

TOPIC_SHIFT_OPENERS = {
    "nah",
    "oke",
    "ok",
    "sekarang",
    "lanjut",
    "berikutnya",
    "selanjutnya",
    "terus",
    "lalu",
    "kemudian",
    "next",
    "anyway",
}

TRAILING_FRAGMENT_TERMS = {
    "dan",
    "atau",
    "yang",
    "untuk",
    "dengan",
    "karena",
    "kalau",
    "kalo",
    "tapi",
    "tetapi",
    "sehingga",
    "supaya",
    "jadi",
    "terus",
    "lalu",
    "kemudian",
    "and",
    "or",
    "because",
    "but",
    "so",
    "then",
    "that",
    "which",
}

CONTEXTUAL_OPENING_PATTERNS = [
    r"^\s*(karena|soalnya|dengan|dan|atau|tapi|tetapi)\b",
    r"^\s*(di situ|disitu|di sini|disini|dari situ|dari sini)\b",
    r"^\s*(ya kan|iya kan|kan|ya|iya)\b",
    r"^\s*(jadi|nah|terus|lalu|kemudian|sebelumnya|tadi)\b",
    r"^\s*(ini|itu|dia|mereka|hal ini|hal itu)\b",
]


@dataclass(frozen=True)
class TextUnit:
    start: float
    end: float
    text: str

    @property
    def duration(self) -> float:
        return max(0.0, self.end - self.start)


class CandidateGenerator:
    def __init__(self, config: ClipSelectionConfig) -> None:
        self.config = config

    def generate(self, transcript: Transcript) -> list[ClipCandidate]:
        units = transcript_to_units(transcript)
        candidates: list[ClipCandidate] = []
        candidate_index = 1
        seen_ranges: set[tuple[int, int]] = set()

        def add_candidate(
            start_index: int,
            end_index: int,
            strategy: str,
            end_reason: str,
        ) -> None:
            nonlocal candidate_index
            if start_index < 0 or end_index >= len(units) or start_index > end_index:
                return
            if not is_viable_clip_start(units[start_index].text):
                return

            start = units[start_index].start
            end = units[end_index].end
            duration = end - start
            if (
                duration < self.config.min_duration_seconds
                or duration > self.config.max_duration_seconds
            ):
                return

            range_key = (round(start * 2), round(end * 2))
            if range_key in seen_ranges:
                return

            text = normalize_spaces(" ".join(unit.text for unit in units[start_index : end_index + 1]))
            if len(tokenize(text)) < 18:
                return

            seen_ranges.add(range_key)
            candidates.append(
                ClipCandidate(
                    id=f"c{candidate_index:03d}",
                    start=start,
                    end=end,
                    text=text,
                    metadata={
                        "generation_strategy": strategy,
                        "complete_discussion": True,
                        "end_reason": end_reason,
                    },
                )
            )
            candidate_index += 1

        for start_index, _ in enumerate(units):
            if not is_viable_clip_start(units[start_index].text):
                continue
            endpoint = self._find_complete_end_index(units, start_index, start_index)
            if endpoint:
                add_candidate(
                    start_index,
                    endpoint[0],
                    "complete_topic_window",
                    endpoint[1],
                )

        anchor_indexes = sorted(
            range(len(units)),
            key=lambda index: unit_moment_score(units[index].text),
            reverse=True,
        )
        if self.config.max_selected_clips > 0:
            anchor_indexes = anchor_indexes[: max(12, self.config.max_selected_clips * 4)]

        for anchor_index in anchor_indexes:
            if unit_moment_score(units[anchor_index].text) <= 0:
                continue

            start_options = self._start_options(units, anchor_index)

            for best_start in start_options:
                endpoint = self._find_complete_end_index(units, best_start, anchor_index)
                if endpoint:
                    add_candidate(
                        best_start,
                        endpoint[0],
                        "impact_anchor",
                        endpoint[1],
                    )

        return candidates

    def _find_complete_end_index(
        self,
        units: list[TextUnit],
        start_index: int,
        anchor_index: int,
    ) -> tuple[int, str] | None:
        best: tuple[int, str] | None = None
        best_score = -1.0

        for end_index in range(max(anchor_index, start_index), len(units)):
            duration = units[end_index].end - units[start_index].start
            if duration > self.config.max_duration_seconds:
                break
            if duration < self.config.min_duration_seconds:
                continue

            text = normalize_spaces(" ".join(unit.text for unit in units[start_index : end_index + 1]))
            end_reason = discussion_end_reason(units, start_index, end_index)
            if not end_reason:
                continue

            score = ending_strength(units[end_index].text, text, duration)
            score += completion_reason_weight(end_reason)
            score += max(0.0, unit_moment_score(units[anchor_index].text)) * 0.35
            score += max(0.0, unit_moment_score(units[start_index].text)) * 0.25
            score -= max(0, anchor_index - start_index) * 0.06

            if score > best_score:
                best = (end_index, end_reason)
                best_score = score

        return best

    def _start_options(self, units: list[TextUnit], anchor_index: int) -> list[int]:
        options: list[int] = []
        lower_bound = max(0, anchor_index - 5)
        for index in range(anchor_index, lower_bound - 1, -1):
            if is_viable_clip_start(units[index].text):
                options.append(index)

        deduped: list[int] = []
        for option in options:
            if option not in deduped:
                deduped.append(option)
        return deduped[:4]


class HeuristicViralScorer:
    def score(self, candidate: ClipCandidate) -> ClipCandidate:
        words = tokenize(candidate.text)
        if not words:
            candidate.score = 0.0
            candidate.reasons = ["Transcript kosong."]
            return candidate

        text_lower = candidate.text.lower()
        opening_text = first_sentence(candidate.text)
        closing_text = last_sentence(candidate.text)
        hook_words = tokenize(opening_text)[:20] or words[:20]
        hook_score = self._hook_score(hook_words, opening_text)
        tension_score = self._keyword_density(text_lower, TENSION_TERMS, cap=0.28)
        emotion_score = self._keyword_density(text_lower, EMOTION_TERMS, cap=0.32)
        contrast_score = self._keyword_density(text_lower, CONTRAST_TERMS, cap=0.24)
        novelty_score = self._keyword_density(text_lower, NOVELTY_TERMS, cap=0.26)
        action_score = self._keyword_density(text_lower, ACTION_TERMS, cap=0.30)
        payoff_score = self._payoff_score(closing_text, text_lower)
        specificity_score = self._specificity_score(candidate.text, words)
        standalone_score = self._standalone_score(opening_text)
        clarity_score = self._clarity_score(candidate.duration, len(words))
        pace_score = self._pace_score(candidate.duration, len(words))
        arc_score = self._arc_score(hook_score, tension_score, contrast_score, payoff_score)
        retention_score = self._retention_score(
            tension_score,
            novelty_score,
            emotion_score,
            contrast_score,
            specificity_score,
            action_score,
        )
        insight_score = self._insight_score(payoff_score, specificity_score, action_score, text_lower)
        completion_score = self._completion_score(closing_text, candidate.text, candidate.metadata)
        information_score = self._information_score(candidate.text, words)
        entertainment_score = self._entertainment_score(candidate.text)
        story_score = self._story_score(candidate.text)
        energy_score = self._energy_score(candidate.text)
        coherence_score = self._coherence_score(candidate.text)
        signal_count = self._signal_count(
            hook_score=hook_score,
            tension_score=tension_score,
            novelty_score=novelty_score,
            emotion_score=emotion_score,
            contrast_score=contrast_score,
            payoff_score=payoff_score,
            action_score=action_score,
            specificity_score=specificity_score,
        )
        filler_penalty = self._filler_penalty(words, opening_text)
        context_penalty = self._context_penalty(opening_text, hook_score)
        generic_penalty = self._generic_penalty(text_lower, opening_text, signal_count)
        boredom_penalty = self._boredom_penalty(
            candidate.text,
            words,
            signal_count=signal_count,
            information_score=information_score,
            entertainment_score=entertainment_score,
            story_score=story_score,
            retention_score=retention_score,
        )
        whole_clip_score = self._whole_clip_score(
            information_score=information_score,
            entertainment_score=entertainment_score,
            story_score=story_score,
            energy_score=energy_score,
            retention_score=retention_score,
            insight_score=insight_score,
            arc_score=arc_score,
            coherence_score=coherence_score,
            completion_score=completion_score,
            boredom_penalty=boredom_penalty,
        )
        incomplete_penalty = 0.0 if completion_score >= 0.46 else 0.42

        final_score = (
            hook_score * 12
            + whole_clip_score * 28
            + retention_score * 14
            + standalone_score * 6
            + payoff_score * 10
            + arc_score * 10
            + insight_score * 8
            + information_score * 8
            + entertainment_score * 8
            + story_score * 8
            + energy_score * 5
            + coherence_score * 4
            + completion_score * 8
            + tension_score * 6
            + novelty_score * 7
            + contrast_score * 5
            + emotion_score * 3
            + specificity_score * 4
            + clarity_score * 3
            + pace_score * 3
            - filler_penalty * 14
            - context_penalty * 18
            - generic_penalty * 22
            - boredom_penalty * 25
            - incomplete_penalty * 20
        )

        candidate.score = round(
            self._apply_quality_caps(
                final_score,
                candidate=candidate,
                opening_text=opening_text,
                closing_text=closing_text,
                hook_score=hook_score,
                retention_score=retention_score,
                payoff_score=payoff_score,
                insight_score=insight_score,
                completion_score=completion_score,
                whole_clip_score=whole_clip_score,
                information_score=information_score,
                entertainment_score=entertainment_score,
                story_score=story_score,
                energy_score=energy_score,
                coherence_score=coherence_score,
                boredom_penalty=boredom_penalty,
                signal_count=signal_count,
                filler_penalty=filler_penalty,
                context_penalty=context_penalty,
                generic_penalty=generic_penalty,
                strongest_trigger=max(
                    tension_score,
                    novelty_score,
                    emotion_score,
                    contrast_score,
                    action_score,
                ),
            ),
            2,
        )
        candidate.reasons = self._reasons(
            hook_score=hook_score,
            tension_score=tension_score,
            novelty_score=novelty_score,
            emotion_score=emotion_score,
            contrast_score=contrast_score,
            payoff_score=payoff_score,
            standalone_score=standalone_score,
            clarity_score=clarity_score,
            pace_score=pace_score,
            retention_score=retention_score,
            insight_score=insight_score,
            completion_score=completion_score,
            whole_clip_score=whole_clip_score,
            information_score=information_score,
            entertainment_score=entertainment_score,
            story_score=story_score,
            energy_score=energy_score,
            coherence_score=coherence_score,
            boredom_penalty=boredom_penalty,
            filler_penalty=filler_penalty,
            context_penalty=context_penalty,
            generic_penalty=generic_penalty,
        )
        candidate.title = candidate.title or build_title(opening_text or candidate.text)
        candidate.caption = candidate.caption or build_caption(candidate.text)
        candidate.hashtags = candidate.hashtags or build_hashtags(candidate.text)
        candidate.metadata.update(
            {
                "heuristic": {
                    "hook_score": round(hook_score, 3),
                    "standalone_score": round(standalone_score, 3),
                    "tension_score": round(tension_score, 3),
                    "novelty_score": round(novelty_score, 3),
                    "emotion_score": round(emotion_score, 3),
                    "contrast_score": round(contrast_score, 3),
                    "payoff_score": round(payoff_score, 3),
                    "action_score": round(action_score, 3),
                    "specificity_score": round(specificity_score, 3),
                    "clarity_score": round(clarity_score, 3),
                    "pace_score": round(pace_score, 3),
                    "arc_score": round(arc_score, 3),
                    "retention_score": round(retention_score, 3),
                    "insight_score": round(insight_score, 3),
                    "completion_score": round(completion_score, 3),
                    "whole_clip_score": round(whole_clip_score, 3),
                    "information_score": round(information_score, 3),
                    "entertainment_score": round(entertainment_score, 3),
                    "story_score": round(story_score, 3),
                    "energy_score": round(energy_score, 3),
                    "coherence_score": round(coherence_score, 3),
                    "signal_count": signal_count,
                    "filler_penalty": round(filler_penalty, 3),
                    "context_penalty": round(context_penalty, 3),
                    "generic_penalty": round(generic_penalty, 3),
                    "boredom_penalty": round(boredom_penalty, 3),
                    "incomplete_penalty": round(incomplete_penalty, 3),
                }
            }
        )
        return candidate

    @staticmethod
    def _hook_score(hook_words: list[str], opening_text: str) -> float:
        opening_lower = opening_text.lower()
        matches = sum(1 for word in hook_words if word in STRONG_HOOK_TERMS)
        pattern_bonus = 0.0
        hook_patterns = [
            r"\b(kenapa|mengapa|why|how)\b",
            r"\b(jangan|stop|never)\b",
            r"\b(kesalahan|salah|gagal|mistake|wrong|fail)\b",
            r"\b(rahasia|secret|truth|faktanya|ternyata)\b",
            r"\b(cara|tips|trik|how to)\b",
            r"\b(banyak orang|kebanyakan|tidak sadar|gak sadar|nggak sadar|most people)\b",
            r"\b(tiba[\s-]?tiba|tak disangka|tidak disangka|gak nyangka|nggak nyangka)\b",
            r"\b(plot twist|ketahuan|terungkap|akhirnya|rahasianya)\b",
        ]
        for pattern in hook_patterns:
            if re.search(pattern, opening_lower):
                pattern_bonus += 0.18

        punctuation_bonus = 0.16 if "?" in opening_text or "!" in opening_text else 0.0
        number_bonus = 0.18 if re.search(r"\b\d+\b", opening_text) else 0.0
        short_opening_bonus = 0.12 if 4 <= len(tokenize(opening_text)) <= 18 else 0.0
        return clamp(
            (matches / 4) + pattern_bonus + punctuation_bonus + number_bonus + short_opening_bonus,
            0.0,
            1.0,
        )

    @staticmethod
    def _keyword_density(text: str, keywords: set[str], cap: float) -> float:
        if not text:
            return 0.0
        matches = sum(1 for keyword in keywords if keyword in text)
        return clamp(matches / max(1, len(keywords) * cap), 0.0, 1.0)

    @staticmethod
    def _payoff_score(closing_text: str, text: str) -> float:
        closing_score = HeuristicViralScorer._keyword_density(
            closing_text.lower(),
            PAYOFF_TERMS,
            cap=0.22,
        )
        global_score = HeuristicViralScorer._keyword_density(text, PAYOFF_TERMS, cap=0.45)
        clear_end_bonus = 0.18 if closing_text.rstrip().endswith((".", "!", "?")) else 0.0
        return clamp((closing_score * 0.72) + (global_score * 0.2) + clear_end_bonus, 0.0, 1.0)

    @staticmethod
    def _specificity_score(text: str, words: list[str]) -> float:
        number_bonus = 0.28 if re.search(r"\b\d+([.,]\d+)?%?\b", text) else 0.0
        example_bonus = 0.24 if re.search(
            r"\b(contoh|misalnya|case|example|framework)\b",
            text.lower(),
        ) else 0.0
        long_word_ratio = len([word for word in words if len(word) >= 7]) / max(1, len(words))
        return clamp(number_bonus + example_bonus + long_word_ratio * 1.3, 0.0, 1.0)

    @staticmethod
    def _standalone_score(opening_text: str) -> float:
        opening_words = tokenize(opening_text)
        if not opening_words:
            return 0.0
        starts_weak = opening_words[0] in WEAK_OPENING_TERMS
        has_contextual_pointer = bool(
            re.search(r"\b(ini|itu|dia|mereka|sebelumnya|tadi|there|that)\b", opening_text.lower())
        )
        has_hook = has_strong_opening(opening_text)
        score = 1.0
        if starts_weak and not has_hook:
            score -= 0.45
        if has_contextual_pointer and not has_hook:
            score -= 0.22
        if len(opening_words) < 4:
            score -= 0.2
        return clamp(score, 0.0, 1.0)

    @staticmethod
    def _clarity_score(duration: float, word_count: int) -> float:
        if duration <= 0 or word_count <= 0:
            return 0.0
        duration_score = 1.0 - min(abs(duration - 34.0) / 34.0, 1.0)
        word_score = 1.0 - min(abs(word_count - 85) / 85, 1.0)
        return clamp((duration_score * 0.6) + (word_score * 0.4), 0.0, 1.0)

    @staticmethod
    def _pace_score(duration: float, word_count: int) -> float:
        if duration <= 0:
            return 0.0
        words_per_second = word_count / duration
        if 2.0 <= words_per_second <= 3.6:
            return 1.0
        if words_per_second < 1.2 or words_per_second > 4.4:
            return 0.25
        return 0.65

    @staticmethod
    def _arc_score(
        hook_score: float,
        tension_score: float,
        contrast_score: float,
        payoff_score: float,
    ) -> float:
        return clamp(
            (hook_score * 0.35)
            + (max(tension_score, contrast_score) * 0.28)
            + (payoff_score * 0.37),
            0.0,
            1.0,
        )

    @staticmethod
    def _retention_score(
        tension_score: float,
        novelty_score: float,
        emotion_score: float,
        contrast_score: float,
        specificity_score: float,
        action_score: float,
    ) -> float:
        strongest_trigger = max(
            tension_score,
            novelty_score,
            contrast_score,
            emotion_score * 0.9,
        )
        return clamp(
            strongest_trigger * 0.72
            + specificity_score * 0.18
            + action_score * 0.10,
            0.0,
            1.0,
        )

    @staticmethod
    def _insight_score(
        payoff_score: float,
        specificity_score: float,
        action_score: float,
        text: str,
    ) -> float:
        concrete_bonus = 0.16 if re.search(
            r"\b(contoh|misalnya|framework|rumus|formula|template|step|langkah)\b",
            text,
        ) else 0.0
        return clamp(
            max(payoff_score, specificity_score * 0.75, action_score * 0.65) + concrete_bonus,
            0.0,
            1.0,
        )

    @staticmethod
    def _information_score(text: str, words: list[str]) -> float:
        lower = text.lower()
        term_score = HeuristicViralScorer._keyword_density(lower, INFORMATION_TERMS, cap=0.24)
        cause_effect_bonus = 0.0
        if re.search(r"\b(karena|sebab|akibat|efeknya|dampaknya|makanya|soalnya|because|therefore)\b", lower):
            cause_effect_bonus += 0.18
        if re.search(r"\b(bukan|tapi|padahal|ternyata|bedanya|instead|however|but)\b", lower):
            cause_effect_bonus += 0.14

        example_bonus = 0.0
        if re.search(r"\b(contoh|misalnya|case|example|data|angka|framework|rumus|formula)\b", lower):
            example_bonus += 0.22
        if re.search(r"\b\d+([.,]\d+)?%?\b", text):
            example_bonus += 0.18

        topic_richness = len(set(topic_tokens(text))) / max(1, len(words))
        return clamp(
            term_score * 0.42
            + cause_effect_bonus
            + example_bonus
            + min(0.22, topic_richness * 1.8),
            0.0,
            1.0,
        )

    @staticmethod
    def _entertainment_score(text: str) -> float:
        lower = text.lower()
        humor_score = HeuristicViralScorer._keyword_density(lower, HUMOR_TERMS, cap=0.20)
        reaction_score = HeuristicViralScorer._keyword_density(lower, ENERGY_TERMS, cap=0.28)
        surprise_bonus = 0.18 if re.search(
            r"\b(tiba[\s-]?tiba|plot twist|gak nyangka|nggak nyangka|tak disangka|absurd)\b",
            lower,
        ) else 0.0
        dialogue_bonus = 0.10 if re.search(r"[\u201c\u201d\"']", text) else 0.0
        return clamp(
            humor_score * 0.58
            + reaction_score * 0.20
            + surprise_bonus
            + dialogue_bonus,
            0.0,
            1.0,
        )

    @staticmethod
    def _story_score(text: str) -> float:
        lower = text.lower()
        story_term_score = HeuristicViralScorer._keyword_density(lower, STORY_TERMS, cap=0.24)
        sequence_bonus = 0.0
        if re.search(r"\b(awalnya|waktu itu|tiba[\s-]?tiba|lalu|kemudian|akhirnya)\b", lower):
            sequence_bonus += 0.18
        if re.search(r"\b(tapi|padahal|ternyata|namun|akhirnya)\b", lower):
            sequence_bonus += 0.16
        consequence_bonus = 0.16 if re.search(
            r"\b(keputusan|konsekuensi|hasilnya|mengubah|berubah|menang|kalah|ketahuan)\b",
            lower,
        ) else 0.0
        return clamp(story_term_score * 0.50 + sequence_bonus + consequence_bonus, 0.0, 1.0)

    @staticmethod
    def _energy_score(text: str) -> float:
        lower = text.lower()
        energy_terms = HeuristicViralScorer._keyword_density(lower, ENERGY_TERMS, cap=0.28)
        punctuation_bonus = min(0.22, (text.count("!") + text.count("?")) * 0.08)
        short_sentence_bonus = 0.0
        sentences = split_sentences(text)
        if sentences:
            average_words = sum(len(tokenize(sentence)) for sentence in sentences) / len(sentences)
            if 5 <= average_words <= 18:
                short_sentence_bonus = 0.12
        return clamp(energy_terms * 0.62 + punctuation_bonus + short_sentence_bonus, 0.0, 1.0)

    @staticmethod
    def _coherence_score(text: str) -> float:
        sentences = split_sentences(text)
        if len(sentences) <= 1:
            return 0.58 if len(topic_tokens(text)) >= 2 else 0.35

        overlaps: list[float] = []
        for left, right in zip(sentences, sentences[1:]):
            left_topics = set(topic_tokens(left))
            right_topics = set(topic_tokens(right))
            if not left_topics or not right_topics:
                overlaps.append(0.18)
                continue
            overlaps.append(len(left_topics & right_topics) / max(1, min(len(left_topics), len(right_topics))))

        average_overlap = sum(overlaps) / max(1, len(overlaps))
        full_topic_count = len(set(topic_tokens(text)))
        structure_bonus = 0.16 if has_usable_ending(last_sentence(text), text) else 0.0
        topic_bonus = min(0.18, full_topic_count / 28)
        return clamp(0.36 + average_overlap * 0.30 + structure_bonus + topic_bonus, 0.0, 1.0)

    @staticmethod
    def _boredom_penalty(
        text: str,
        words: list[str],
        *,
        signal_count: int,
        information_score: float,
        entertainment_score: float,
        story_score: float,
        retention_score: float,
    ) -> float:
        lower = text.lower()
        phrase_hits = sum(1 for phrase in BORING_TERMS if phrase in lower)
        generic_hits = sum(1 for phrase in GENERIC_PHRASES if phrase in lower)
        filler_ratio = sum(1 for word in words if word in FILLER_TERMS) / max(1, len(words))
        transition_hits = len(re.findall(r"\b(kemudian|lalu|selanjutnya|berikutnya|terus)\b", lower))
        value_pull = max(information_score, entertainment_score, story_score, retention_score)
        low_value_penalty = 0.28 if value_pull < 0.38 else 0.0
        low_signal_penalty = 0.18 if signal_count < 3 else 0.0
        lexical_diversity = len(set(words)) / max(1, len(words))
        repetition_penalty = 0.14 if len(words) >= 28 and lexical_diversity < 0.46 else 0.0

        return clamp(
            phrase_hits * 0.10
            + generic_hits * 0.08
            + filler_ratio * 3.0
            + min(0.18, transition_hits * 0.04)
            + low_value_penalty
            + low_signal_penalty
            + repetition_penalty,
            0.0,
            1.0,
        )

    @staticmethod
    def _whole_clip_score(
        *,
        information_score: float,
        entertainment_score: float,
        story_score: float,
        energy_score: float,
        retention_score: float,
        insight_score: float,
        arc_score: float,
        coherence_score: float,
        completion_score: float,
        boredom_penalty: float,
    ) -> float:
        content_pull = max(information_score, entertainment_score, story_score)
        score = (
            content_pull * 0.34
            + retention_score * 0.16
            + insight_score * 0.14
            + arc_score * 0.12
            + coherence_score * 0.10
            + completion_score * 0.08
            + energy_score * 0.06
            - boredom_penalty * 0.36
        )
        return clamp(score, 0.0, 1.0)

    @staticmethod
    def _completion_score(
        closing_text: str,
        full_text: str,
        metadata: dict[str, object],
    ) -> float:
        score = 0.0
        if metadata.get("complete_discussion") is True:
            score += 0.46

        end_reason = str(metadata.get("end_reason") or "")
        score += {
            "payoff": 0.34,
            "topic_shift": 0.26,
            "pause": 0.20,
            "source_end": 0.14,
        }.get(end_reason, 0.0)

        has_strong_end = has_strong_closure(closing_text, full_text)
        has_usable_end = has_usable_ending(closing_text, full_text)

        if has_strong_end:
            score += 0.52
        elif has_usable_end:
            score += 0.28

        if metadata.get("complete_discussion") is not True and has_usable_end:
            score += 0.18

        if is_trailing_fragment(closing_text):
            score -= 0.42

        return clamp(score, 0.0, 1.0)

    @staticmethod
    def _signal_count(
        *,
        hook_score: float,
        tension_score: float,
        novelty_score: float,
        emotion_score: float,
        contrast_score: float,
        payoff_score: float,
        action_score: float,
        specificity_score: float,
    ) -> int:
        thresholds = [
            hook_score >= 0.62,
            tension_score >= 0.32,
            novelty_score >= 0.32,
            emotion_score >= 0.38,
            contrast_score >= 0.38,
            payoff_score >= 0.30,
            action_score >= 0.42,
            specificity_score >= 0.34,
        ]
        return sum(1 for passed in thresholds if passed)

    @staticmethod
    def _filler_penalty(words: list[str], opening_text: str) -> float:
        if not words:
            return 0.0
        filler_count = sum(1 for word in words if word in FILLER_TERMS)
        opening_words = tokenize(opening_text)
        opening_filler = 1 if opening_words and opening_words[0] in FILLER_TERMS else 0
        return clamp((filler_count / max(1, len(words))) * 4.0 + opening_filler * 0.35, 0.0, 1.0)

    @staticmethod
    def _context_penalty(opening_text: str, hook_score: float) -> float:
        opening_words = tokenize(opening_text)
        if not opening_words:
            return 0.4
        starts_weak = opening_words[0] in WEAK_OPENING_TERMS
        pointer_count = len(
            re.findall(r"\b(ini|itu|dia|mereka|tadi|sebelumnya|that|it|they)\b", opening_text.lower())
        )
        penalty = 0.0
        if starts_weak and hook_score < 0.55:
            penalty += 0.42
        penalty += min(0.32, pointer_count * 0.08)
        return clamp(penalty, 0.0, 1.0)

    @staticmethod
    def _generic_penalty(text: str, opening_text: str, signal_count: int) -> float:
        opening_lower = opening_text.lower()
        phrase_hits = sum(1 for phrase in GENERIC_PHRASES if phrase in text)
        starts_like_intro = bool(
            re.search(
                r"^\s*(hai|halo|oke|ok|nah|jadi|hari ini|welcome|today|in this video)\b",
                opening_lower,
            )
        )
        low_signal_penalty = 0.18 if signal_count < 2 else 0.0
        return clamp(
            min(0.54, phrase_hits * 0.18)
            + (0.22 if starts_like_intro else 0.0)
            + low_signal_penalty,
            0.0,
            1.0,
        )

    @staticmethod
    def _apply_quality_caps(
        raw_score: float,
        *,
        candidate: ClipCandidate,
        opening_text: str,
        closing_text: str,
        hook_score: float,
        retention_score: float,
        payoff_score: float,
        insight_score: float,
        completion_score: float,
        whole_clip_score: float,
        information_score: float,
        entertainment_score: float,
        story_score: float,
        energy_score: float,
        coherence_score: float,
        boredom_penalty: float,
        signal_count: int,
        filler_penalty: float,
        context_penalty: float,
        generic_penalty: float,
        strongest_trigger: float,
    ) -> float:
        score = clamp(raw_score, 0.0, 100.0)
        content_value_score = max(information_score, entertainment_score, story_score)

        if not is_viable_clip_start(opening_text):
            score = min(score, 72.0)
        if not has_standalone_opening(candidate.text):
            score = min(score, 70.0)
        if hook_score < 0.52 and whole_clip_score < 0.68:
            score = min(score, 76.0)
        if (
            (retention_score < 0.56 or strongest_trigger < 0.44)
            and whole_clip_score < 0.68
            and information_score < 0.70
        ):
            score = min(score, 78.0)
        if signal_count < 3:
            score = min(score, 74.0)
        if whole_clip_score < 0.52:
            score = min(score, 72.0)
        if whole_clip_score < 0.62:
            score = min(score, 80.0)
        if content_value_score < 0.45:
            score = min(score, 74.0)
        if coherence_score < 0.42:
            score = min(score, 76.0)
        if payoff_score < 0.18 and insight_score < 0.30:
            score = min(score, 76.0)
        if completion_score < 0.70:
            score = min(score, 81.0)
        if completion_score < 0.58 or not has_usable_ending(closing_text, candidate.text):
            score = min(score, 70.0)
        if boredom_penalty >= 0.32:
            score = min(score, 76.0)
        if boredom_penalty >= 0.48:
            score = min(score, 66.0)
        if filler_penalty >= 0.24 or context_penalty >= 0.28 or generic_penalty >= 0.26:
            score = min(score, 79.0)
        if filler_penalty >= 0.35 or context_penalty >= 0.35 or generic_penalty >= 0.34:
            score = min(score, 68.0)

        return score

    @staticmethod
    def _reasons(
        *,
        hook_score: float,
        tension_score: float,
        novelty_score: float,
        emotion_score: float,
        contrast_score: float,
        payoff_score: float,
        standalone_score: float,
        clarity_score: float,
        pace_score: float,
        retention_score: float,
        insight_score: float,
        completion_score: float,
        whole_clip_score: float,
        information_score: float,
        entertainment_score: float,
        story_score: float,
        energy_score: float,
        coherence_score: float,
        boredom_penalty: float,
        filler_penalty: float,
        context_penalty: float,
        generic_penalty: float,
    ) -> list[str]:
        reasons = []
        if hook_score >= 0.6:
            reasons.append("Opening cukup kuat untuk menahan perhatian.")
        if standalone_score >= 0.78:
            reasons.append("Clip bisa dipahami tanpa konteks panjang.")
        if retention_score >= 0.58:
            reasons.append("Ada trigger retention yang cukup kuat.")
        if insight_score >= 0.5:
            reasons.append("Clip punya insight/payoff yang bisa berdiri sendiri.")
        if completion_score >= 0.62:
            reasons.append("Pembahasan punya ending yang terasa selesai.")
        if whole_clip_score >= 0.62:
            reasons.append("Isi keseluruhan clip punya value yang cukup kuat.")
        if information_score >= 0.55:
            reasons.append("Clip berisi informasi, contoh, atau insight yang konkret.")
        if entertainment_score >= 0.45:
            reasons.append("Ada unsur hiburan, reaksi, atau lelucon yang bisa bikin clip hidup.")
        if story_score >= 0.50:
            reasons.append("Ada alur cerita, reveal, atau konsekuensi yang terasa menarik.")
        if energy_score >= 0.48:
            reasons.append("Suasana/tempo clip terasa lebih hidup.")
        if coherence_score < 0.42:
            reasons.append("Alur clip kurang nyambung dari awal sampai akhir.")
        if boredom_penalty >= 0.32:
            reasons.append("Clip berisiko terasa boring atau terlalu umum.")
        if tension_score >= 0.42:
            reasons.append("Ada masalah, stakes, atau konflik yang bikin orang lanjut nonton.")
        if novelty_score >= 0.42:
            reasons.append("Ada angle baru/counterintuitive yang lebih shareable.")
        if emotion_score >= 0.5:
            reasons.append("Ada kata/tema emosional yang bisa memicu reaksi.")
        if contrast_score >= 0.45:
            reasons.append("Ada kontras atau twist yang cocok untuk short-form.")
        if payoff_score >= 0.45:
            reasons.append("Bagian akhir punya payoff atau kesimpulan.")
        if clarity_score >= 0.7:
            reasons.append("Durasi dan kepadatan informasi cocok untuk Shorts/Reels/TikTok.")
        if pace_score >= 0.85:
            reasons.append("Tempo bicara terasa padat.")
        if filler_penalty >= 0.35:
            reasons.append("Ada filler yang menurunkan retention.")
        if context_penalty >= 0.35:
            reasons.append("Opening agak bergantung konteks.")
        if generic_penalty >= 0.3:
            reasons.append("Ada pola intro/generic yang menurunkan potensi viral.")
        return reasons or ["Clip cukup solid, tapi hook/payoff bisa ditingkatkan."]


class GeminiMetadataEnhancer:
    def __init__(self, model: str, api_key: str | None = None, timeout_seconds: float = 90.0) -> None:
        self.model = model
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self.timeout_seconds = timeout_seconds

    def enhance(
        self,
        candidates: list[ClipCandidate],
        min_score: float,
        max_selected_clips: int | None,
    ) -> list[ClipCandidate]:
        if not candidates:
            return []
        if not self.api_key:
            raise RuntimeError("GEMINI_API_KEY is required for LLM scoring.")

        logger.info(
            "gemini scoring request started model=%s candidates=%s threshold=%s limit=%s",
            self.model,
            len(candidates),
            min_score,
            "quality_gate_only" if not max_selected_clips else max_selected_clips,
        )

        request_body = {
            "systemInstruction": {
                "parts": [
                    {
                        "text": (
                        "You are an elite short-form video producer. Rank clips by retention "
                        "and share potential for YouTube Shorts, TikTok, and Reels. Reject "
                        "generic intros, inside-context openings, rambling explanations, and "
                        "clips without payoff. Judge the whole clip, not just keywords in the "
                        "opening: information value, humor, story/reveal, emotional atmosphere, "
                        "pacing, and whether a real viewer would stay. Prefer clips with a sharp "
                        "first 1-3 seconds, clear tension, novelty, specificity, and a satisfying ending. Reject clips "
                        "where the speaker is still mid-explanation or the discussion would need "
                        "more than 2 minutes 30 seconds to finish. Do not invent or prepend teaser "
                        "segments; judge the continuous candidate clip exactly as given. Be "
                        "selective: it is better to return zero clips than weak clips. Return only JSON."
                        )
                    }
                ]
            },
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {
                            "text": json.dumps(
                                self._selection_payload(candidates, min_score, max_selected_clips),
                                ensure_ascii=False,
                            )
                        }
                    ],
                },
            ],
            "generationConfig": {
                "temperature": 0.2,
                "responseMimeType": "application/json",
            },
        }

        content = self._generate_json(request_body)
        payload = json.loads(extract_json_object(content))
        by_id = {candidate.id: candidate for candidate in candidates}

        clip_items = payload.get("clips", [])
        if not isinstance(clip_items, list):
            return []

        enhanced: list[ClipCandidate] = []
        for item in clip_items:
            candidate = by_id.get(str(item.get("id")))
            if not candidate:
                continue

            heuristic_score = float(candidate.score)
            llm_score = clamp(float(item.get("score", candidate.score)), 0, 100)
            candidate.metadata["llm_score"] = round(llm_score, 2)
            candidate.metadata["heuristic_score_before_llm"] = round(heuristic_score, 2)
            candidate.score = round(min(llm_score, heuristic_score + 8.0), 2)
            reason = str(item.get("reason") or "").strip()
            if reason:
                candidate.reasons = [reason]
            candidate.title = str(item.get("title") or candidate.title).strip()
            candidate.caption = str(item.get("caption") or candidate.caption).strip()
            hashtags = item.get("hashtags")
            if isinstance(hashtags, list):
                candidate.hashtags = [normalize_hashtag(str(tag)) for tag in hashtags][:8]
            candidate.metadata["llm_provider"] = "gemini"
            candidate.metadata["llm_model"] = self.model
            candidate.metadata["llm_selected"] = True
            enhanced.append(candidate)

        enhanced.sort(key=lambda candidate: candidate.score, reverse=True)
        logger.info(
            "gemini scoring response parsed model=%s selected=%s",
            self.model,
            len(enhanced),
        )
        if max_selected_clips and max_selected_clips > 0:
            return enhanced[:max_selected_clips]
        return enhanced

    @staticmethod
    def _selection_payload(
        candidates: list[ClipCandidate],
        min_score: float,
        max_selected_clips: int | None,
    ) -> dict[str, object]:
        return {
            "instruction": (
                "Return JSON with key `clips`. Include only clips that feel like a "
                "complete short. For educational/business videos, require a strong "
                "overall idea: useful information, a specific insight/example, a clear "
                "problem or surprising angle, and payoff. Do not keep a clip merely because "
                "it contains viral words like 'ternyata', 'rahasia', 'gagal', or 'penting'. "
                "A clip must contain the full discussion arc until the speaker finishes "
                "the point. If the topic continues past the candidate ending, reject it. "
                "If finishing the topic would exceed 2 minutes 30 seconds, reject it. "
                "For story/review/entertainment videos, prefer conflict, surprise, "
                "plot twist, emotional reaction, reveal, high-stakes moment, jokes, "
                "funny/awkward atmosphere, or a scene people would debate/share. Reject generic intros, setup-only "
                "context, summary filler, rambling explanations, clips that need too "
                "much prior context, and clips that are merely informative without "
                "curiosity, emotion, useful insight, humor, or story movement. The actual "
                "first spoken seconds should not feel like dead context, but the final "
                "decision must be based on the full candidate's meaning and watchability. "
                "Reject clips that feel boring even if their heuristic score is high. "
                "Each item must contain id, score 0-100, reason, title, caption, and hashtags. "
                "Caption must be upload-ready Indonesian copy, "
                "1-2 punchy sentences, with curiosity/benefit/reason to watch, not a raw "
                "transcript excerpt, and without hashtags inside the caption. Hashtags "
                "must contain 6-10 relevant tags including short-form platform tags. "
                "Return an empty clips array if none are strong enough for a creator to confidently post. "
                "Do not force a target quantity. Write "
                "punchy Indonesian titles/captions if the transcript is Indonesian."
            ),
            "minimum_score_to_keep": min_score,
            "max_safety_limit": "quality_gate_only" if not max_selected_clips else max_selected_clips,
            "candidates": [
                {
                    "id": candidate.id,
                    "start": candidate.start,
                    "end": candidate.end,
                    "duration": candidate.duration,
                    "heuristic_score": candidate.score,
                    "features": candidate.metadata.get("heuristic", {}),
                    "text": candidate.text[:2200],
                }
                for candidate in candidates
            ],
        }

    def _generate_json(self, request_body: dict[str, object]) -> str:
        model = urllib.parse.quote(self.model, safe="")
        request = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
            data=json.dumps(request_body, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "x-goog-api-key": self.api_key or "",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                response_body = response.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            error_body = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Gemini API returned {exc.code}: {error_body}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Gemini API request failed: {exc}") from exc

        return extract_gemini_text(json.loads(response_body))


class ClipSelector:
    def __init__(
        self,
        config: ClipSelectionConfig,
        scorer: HeuristicViralScorer | None = None,
        llm_enhancer: GeminiMetadataEnhancer | None = None,
    ) -> None:
        self.config = config
        self.generator = CandidateGenerator(config)
        self.scorer = scorer or HeuristicViralScorer()
        self.llm_enhancer = llm_enhancer

    def select(self, transcript: Transcript) -> list[ClipCandidate]:
        candidates = self.generator.generate(transcript)
        scored = [self.scorer.score(candidate) for candidate in candidates]
        scored.sort(key=lambda candidate: candidate.score, reverse=True)
        selection_limit = self._selection_limit(transcript)

        preselect_limit = self._preselect_limit(scored, selection_limit)
        preselected = self._remove_overlaps(scored, limit=preselect_limit)
        heuristic_interesting = self._filter_interesting(preselected)

        if self.llm_enhancer:
            try:
                enhanced = self.llm_enhancer.enhance(
                    preselected,
                    min_score=self.config.min_viral_score,
                    max_selected_clips=selection_limit,
                )
                llm_interesting = self._filter_interesting(enhanced, trust_llm=True)
                merged = self._merge_candidates(llm_interesting, heuristic_interesting)
                selected = self._remove_overlaps(
                    sorted(merged, key=lambda candidate: candidate.score, reverse=True),
                    limit=selection_limit,
                )
                self._log_selection(
                    candidates,
                    preselected,
                    heuristic_interesting,
                    selected,
                    selection_limit=selection_limit,
                    llm_selected=len(llm_interesting),
                )
                return selected
            except Exception as exc:
                logger.warning("llm scoring failed provider=gemini error=%s", exc)
                for candidate in preselected:
                    candidate.metadata["llm_error"] = str(exc)

        selected = self._remove_overlaps(
            heuristic_interesting,
            limit=selection_limit,
        )
        self._log_selection(
            candidates,
            preselected,
            heuristic_interesting,
            selected,
            selection_limit=selection_limit,
        )
        return selected

    def _selection_limit(self, transcript: Transcript) -> int | None:
        max_selected = self.config.max_selected_clips if self.config.max_selected_clips > 0 else None
        if self.config.max_clips_per_hour <= 0:
            return max_selected

        duration = transcript.duration_seconds or 3600.0
        hourly_limit = max(
            1,
            round((max(duration, 1.0) / 3600.0) * self.config.max_clips_per_hour),
        )
        if max_selected is None:
            return hourly_limit
        return max(1, min(max_selected, hourly_limit))

    def _preselect_limit(
        self,
        scored: list[ClipCandidate],
        selection_limit: int | None,
    ) -> int | None:
        if selection_limit is None:
            return None
        return max(
            selection_limit,
            selection_limit * self.config.preselect_multiplier,
            16,
        )

    def _filter_interesting(
        self,
        candidates: list[ClipCandidate],
        *,
        trust_llm: bool = False,
    ) -> list[ClipCandidate]:
        if not candidates:
            return []

        score_floor = self.config.min_viral_score

        if trust_llm:
            filtered = [
                candidate
                for candidate in candidates
                if candidate.score > score_floor
                and candidate.metadata.get("llm_selected") is True
                and is_publishable_candidate(candidate)
                and is_complete_clip_candidate(candidate, self.config.max_duration_seconds)
            ]
            return filtered

        filtered = [
            candidate
            for candidate in candidates
            if candidate.score > score_floor
            and is_publishable_candidate(candidate)
            and is_complete_clip_candidate(candidate, self.config.max_duration_seconds)
        ]
        return filtered

    @staticmethod
    def _merge_candidates(
        primary: list[ClipCandidate],
        fallback: list[ClipCandidate],
    ) -> list[ClipCandidate]:
        merged: list[ClipCandidate] = []
        seen: set[str] = set()
        for candidate in [*primary, *fallback]:
            if candidate.id in seen:
                continue
            seen.add(candidate.id)
            merged.append(candidate)
        return merged

    def _log_selection(
        self,
        candidates: list[ClipCandidate],
        preselected: list[ClipCandidate],
        interesting: list[ClipCandidate],
        selected: list[ClipCandidate],
        *,
        selection_limit: int | None,
        llm_selected: int | None = None,
    ) -> None:
        top_scores = ", ".join(
            f"{candidate.id}:{candidate.score:.1f}"
            for candidate in sorted(candidates, key=lambda item: item.score, reverse=True)[:8]
        )
        logger.info(
            "clip selection summary candidates=%s preselected=%s above_threshold=%s selected=%s "
            "limit=%s threshold=%s llm_selected=%s top_scores=%s",
            len(candidates),
            len(preselected),
            len(interesting),
            len(selected),
            "unlimited" if selection_limit is None else selection_limit,
            self.config.min_viral_score,
            "-" if llm_selected is None else llm_selected,
            top_scores or "-",
        )

    def _remove_overlaps(
        self,
        candidates: list[ClipCandidate],
        limit: int | None,
    ) -> list[ClipCandidate]:
        selected: list[ClipCandidate] = []
        for candidate in candidates:
            if all(
                overlap_ratio(candidate, existing) <= self.config.overlap_threshold
                for existing in selected
            ):
                selected.append(candidate)
            if limit is not None and len(selected) >= limit:
                break
        return selected


def transcript_to_units(transcript: Transcript) -> list[TextUnit]:
    units: list[TextUnit] = []
    for segment in transcript.segments:
        text = normalize_spaces(segment.text)
        if not text:
            continue
        if segment.words:
            units.extend(words_to_units(segment.words))
            continue

        sentences = split_sentences(text)
        if len(sentences) <= 1:
            units.append(TextUnit(start=segment.start, end=segment.end, text=text))
            continue

        total_chars = sum(max(1, len(sentence)) for sentence in sentences)
        cursor = segment.start
        duration = max(0.1, segment.end - segment.start)
        for index, sentence in enumerate(sentences):
            if index == len(sentences) - 1:
                end = segment.end
            else:
                end = cursor + duration * (max(1, len(sentence)) / total_chars)
            units.append(TextUnit(start=cursor, end=end, text=sentence))
            cursor = end

    return merge_tiny_units(units)


def words_to_units(words: list[WordTimestamp]) -> list[TextUnit]:
    units: list[TextUnit] = []
    current: list[WordTimestamp] = []

    for word in words:
        cleaned = normalize_spaces(word.word)
        if not cleaned:
            continue

        if current and word.start - current[-1].end > 0.8:
            units.append(words_to_unit(current))
            current = []

        current.append(
            WordTimestamp(
                word=cleaned,
                start=word.start,
                end=word.end,
            )
        )

        if cleaned.endswith((".", "?", "!")) and len(current) >= 3:
            units.append(words_to_unit(current))
            current = []
        elif len(current) >= 26:
            units.append(words_to_unit(current))
            current = []

    if current:
        units.append(words_to_unit(current))

    return [unit for unit in units if unit.duration > 0]


def words_to_unit(words: list[WordTimestamp]) -> TextUnit:
    return TextUnit(
        start=words[0].start,
        end=max(words[-1].end, words[0].start + 0.1),
        text=normalize_spaces(" ".join(word.word for word in words)),
    )


def split_sentences(text: str) -> list[str]:
    primary_parts = [
        normalize_spaces(part)
        for part in re.split(r"(?<=[.!?])\s+", text)
        if normalize_spaces(part)
    ]
    refined_parts: list[str] = []

    for part in primary_parts:
        comma_parts = [
            normalize_spaces(item)
            for item in re.split(r"(?<=[,;:])\s+", part)
            if normalize_spaces(item)
        ]
        if (
            len(comma_parts) > 1
            and len(tokenize(part)) > 14
            and all(len(tokenize(item)) >= 2 for item in comma_parts)
        ):
            refined_parts.extend(comma_parts)
            continue

        if len(tokenize(part)) <= 34:
            refined_parts.append(part)
            continue

        refined_parts.extend(split_by_word_count(part, max_words=26))

    return refined_parts


def split_by_word_count(text: str, max_words: int) -> list[str]:
    words = text.split()
    if len(words) <= max_words:
        return [normalize_spaces(text)]
    chunks = []
    for index in range(0, len(words), max_words):
        chunks.append(normalize_spaces(" ".join(words[index : index + max_words])))
    return chunks


def merge_tiny_units(units: list[TextUnit]) -> list[TextUnit]:
    if not units:
        return []

    merged: list[TextUnit] = []
    buffer = units[0]
    for unit in units[1:]:
        if buffer.duration < 2.0 or len(tokenize(buffer.text)) < 5:
            buffer = TextUnit(
                start=buffer.start,
                end=unit.end,
                text=normalize_spaces(f"{buffer.text} {unit.text}"),
            )
            continue
        merged.append(buffer)
        buffer = unit
    merged.append(buffer)
    return merged


def should_end_clip(text: str) -> bool:
    stripped = text.strip()
    if stripped.endswith(("?", "!")):
        return True
    lower = stripped.lower()
    if has_payoff_signal(lower):
        return True
    return stripped.endswith(".")


def is_moment_start(text: str) -> bool:
    return is_viable_clip_start(text)


def is_viable_clip_start(text: str) -> bool:
    return is_native_hook_start(text) or is_meaningful_setup_start(text)


def is_meaningful_setup_start(text: str) -> bool:
    opening = first_sentence(text)
    opening_lower = opening.lower()
    opening_words = tokenize(opening)
    if len(opening_words) < 5:
        return False
    if is_contextual_dead_start(opening):
        return False
    if any(re.search(pattern, opening_lower) for pattern in CONTEXTUAL_OPENING_PATTERNS):
        return False

    setup_patterns = [
        r"\b(ada satu hal|ada alasan|satu hal|bagian paling|yang bikin|yang membuat)\b",
        r"\b(awalnya|di awal|pertama kali).*\b(tapi|padahal|ternyata|akhirnya)\b",
        r"\b(contoh paling|data ini|angka ini|pola ini|strategi ini).*\b(gagal|berubah|menarik|penting)\b",
        r"\b(lelucon|kejadian|scene|momen).*\b(lucu|aneh|absurd|penting|berubah)\b",
    ]
    if any(re.search(pattern, opening_lower) for pattern in setup_patterns):
        return len(topic_tokens(opening)) >= 2

    has_specific_setup = bool(re.search(r"\b\d+([.,]\d+)?%?\b", opening))
    has_concrete_topic = len(topic_tokens(opening)) >= 3
    has_meaning_signal = any(term in opening_lower for term in INFORMATION_TERMS | STORY_TERMS)
    return has_specific_setup and has_concrete_topic and has_meaning_signal


def is_contextual_dead_start(text: str) -> bool:
    lower = text.lower()
    return bool(
        re.search(
            r"^\s*(hai|halo|oke|ok|hari ini|welcome|sebelum|sekarang kita|"
            r"di video kali ini|langsung aja|seperti biasa)\b",
            lower,
        )
    )


def is_native_hook_start(text: str) -> bool:
    opening = first_sentence(text)
    opening_lower = opening.lower()
    opening_words = tokenize(opening)
    if len(opening_words) < 3:
        return False
    if any(re.search(pattern, opening_lower) for pattern in CONTEXTUAL_OPENING_PATTERNS):
        return False
    if re.search(
        r"^\s*(hai|halo|oke|ok|hari ini|welcome|today|in this video|di video kali ini)\b",
        opening_lower,
    ):
        return False

    moment_score = unit_moment_score(opening)
    has_question_or_exclaim = "?" in opening or "!" in opening
    has_named_hook = has_strong_opening(opening)
    has_tension_or_novelty = any(
        term in opening_lower
        for term in TENSION_TERMS | NOVELTY_TERMS | CONTRAST_TERMS | EMOTION_TERMS
    )
    has_specific_number = bool(re.search(r"\b\d+([.,]\d+)?%?\b", opening))

    if not (has_named_hook or moment_score >= 0.82 or has_question_or_exclaim):
        return False
    if not (has_tension_or_novelty or has_specific_number or has_question_or_exclaim):
        return False

    topic_word_count = len(topic_tokens(opening))
    return topic_word_count >= 2 or has_named_hook


def discussion_end_reason(
    units: list[TextUnit],
    start_index: int,
    end_index: int,
) -> str:
    candidate_text = normalize_spaces(
        " ".join(unit.text for unit in units[start_index : end_index + 1])
    )
    end_text = units[end_index].text
    if is_trailing_fragment(end_text):
        return ""

    if has_strong_closure(end_text, candidate_text):
        return "payoff"

    next_unit = units[end_index + 1] if end_index + 1 < len(units) else None
    if next_unit is None:
        return "source_end" if has_usable_ending(end_text, candidate_text) else ""

    gap = next_unit.start - units[end_index].end
    if gap >= 2.2 and has_usable_ending(end_text, candidate_text):
        return "pause"

    if is_topic_shift(candidate_text, next_unit.text) and has_usable_ending(
        end_text,
        candidate_text,
    ):
        return "topic_shift"

    return ""


def completion_reason_weight(reason: str) -> float:
    return {
        "payoff": 2.4,
        "topic_shift": 1.7,
        "pause": 1.2,
        "source_end": 0.8,
    }.get(reason, 0.0)


def has_strong_closure(end_text: str, candidate_text: str) -> bool:
    end_lower = end_text.lower()
    candidate_tail_lower = tail_sentences(candidate_text, count=2).lower()
    has_strong_end = any(term in end_lower for term in STRONG_PAYOFF_TERMS) or bool(
        re.search(
            r"\b(jadi|so)\s+(kalau|kalo|intinya|kesimpulannya|hasilnya|makanya|solusinya|"
            r"caranya|tipsnya|mulai|buka|gunakan|pakai|kasih|hindari|jangan)\b",
            end_lower,
        )
    )
    has_strong_candidate_signal = any(
        term in candidate_tail_lower for term in STRONG_PAYOFF_TERMS
    ) or bool(
        re.search(
            r"\b(jadi|so)\s+(kalau|kalo|intinya|kesimpulannya|hasilnya|makanya|solusinya|"
            r"caranya|tipsnya|mulai|buka|gunakan|pakai|kasih|hindari|jangan)\b",
            candidate_tail_lower,
        )
    )
    return (
        has_strong_end
        or (
            has_strong_candidate_signal
            and end_text.strip().endswith((".", "!", "?"))
        )
        or bool(
            re.search(
                r"\b(intinya|kesimpulannya|makanya|akhirnya|hasilnya|jawabannya|"
                r"solusinya|pelajarannya|that's why|therefore)\b",
                end_lower,
            )
        )
    )


def has_usable_ending(end_text: str, candidate_text: str) -> bool:
    if is_trailing_fragment(end_text):
        return False
    stripped = end_text.strip()
    return (
        has_strong_closure(end_text, candidate_text)
        or (
            stripped.endswith((".", "!", "?"))
            and has_payoff_signal(tail_sentences(candidate_text, count=2))
        )
    )


def has_payoff_signal(text: str) -> bool:
    lower = text.lower()
    return any(term in lower for term in STRONG_PAYOFF_TERMS) or bool(
        re.search(
            r"\b(jadi|so)\s+(kalau|kalo|intinya|kesimpulannya|hasilnya|makanya|solusinya|"
            r"caranya|tipsnya|mulai|buka|gunakan|pakai|kasih|hindari|jangan)\b",
            lower,
        )
    )


def is_trailing_fragment(text: str) -> bool:
    stripped = normalize_spaces(text).strip()
    if not stripped:
        return True
    if stripped.endswith((",", ";", ":")):
        return True
    words = tokenize(stripped)
    return bool(words and words[-1] in TRAILING_FRAGMENT_TERMS)


def is_topic_shift(current_text: str, next_text: str) -> bool:
    next_words = tokenize(next_text)
    if not next_words:
        return False

    starts_with_shift = next_words[0] in TOPIC_SHIFT_OPENERS
    next_has_hook = has_strong_opening(next_text) or unit_moment_score(next_text) >= 0.85
    overlap = keyword_overlap_ratio(current_text, next_text)

    return (starts_with_shift and overlap < 0.28) or (next_has_hook and overlap < 0.42)


def keyword_overlap_ratio(left: str, right: str) -> float:
    left_tokens = set(topic_tokens(left))
    right_tokens = set(topic_tokens(right))
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / max(1, min(len(left_tokens), len(right_tokens)))


def topic_tokens(text: str) -> list[str]:
    return [
        token
        for token in tokenize(text)
        if len(token) >= 5 and token not in STOPWORDS and token not in FILLER_TERMS
    ]


def ending_strength(end_text: str, candidate_text: str, duration: float) -> float:
    end_lower = end_text.lower()
    candidate_tail = tail_sentences(candidate_text, count=2)
    score = 0.0
    if has_payoff_signal(end_lower):
        score += 2.0
    if has_payoff_signal(candidate_tail):
        score += 0.8
    if any(term in candidate_text.lower() for term in CONTRAST_TERMS):
        score += 0.35
    if end_text.strip().endswith(("!", "?")):
        score += 0.25
    score += 1.0 - min(abs(duration - 38.0) / 38.0, 1.0)
    return score


def unit_moment_score(text: str) -> float:
    lower = text.lower()
    words = tokenize(text)
    if not words:
        return 0.0
    score = 0.0
    if has_strong_opening(text):
        score += 1.2
    score += sum(0.22 for term in TENSION_TERMS if term in lower)
    score += sum(0.2 for term in NOVELTY_TERMS if term in lower)
    score += sum(0.16 for term in EMOTION_TERMS if term in lower)
    if "?" in text or "!" in text:
        score += 0.3
    if re.search(r"\b\d+([.,]\d+)?%?\b", text):
        score += 0.22
    return score


def has_strong_opening(text: str) -> bool:
    lower = text.lower()
    return (
        any(term in lower for term in STRONG_HOOK_TERMS)
        or bool(
            re.search(
                r"\b(kenapa|mengapa|why|how|jangan|stop|rahasia|secret|"
                r"banyak orang|kebanyakan|tidak sadar|gak sadar|nggak sadar|"
                r"tiba[\s-]?tiba|plot twist|tak disangka|tidak disangka|"
                r"gak nyangka|nggak nyangka|ketahuan|terungkap|akhirnya)\b",
                lower,
            )
        )
        or "?" in text
    )


def first_sentence(text: str) -> str:
    sentences = split_sentences(text)
    return sentences[0] if sentences else normalize_spaces(text)


def last_sentence(text: str) -> str:
    sentences = split_sentences(text)
    return sentences[-1] if sentences else normalize_spaces(text)


def tail_sentences(text: str, count: int = 2) -> str:
    sentences = split_sentences(text)
    if not sentences:
        return normalize_spaces(text)
    return normalize_spaces(" ".join(sentences[-count:]))


def has_standalone_opening(text: str) -> bool:
    opening = first_sentence(text)
    opening_lower = opening.lower()
    opening_words = tokenize(opening)
    if len(opening_words) < 3:
        return False
    if len(opening_words) < 5 and not has_strong_opening(opening):
        return False

    if any(re.search(pattern, opening_lower) for pattern in CONTEXTUAL_OPENING_PATTERNS):
        return False

    pointer_count = len(
        re.findall(
            r"\b(ini|itu|dia|mereka|tersebut|tadi|sebelumnya|di situ|disitu|"
            r"di sini|disini|hal ini|hal itu)\b",
            opening_lower,
        )
    )
    if pointer_count >= 2 and not has_strong_opening(opening):
        return False

    topic_word_count = len(topic_tokens(opening))
    if topic_word_count < 2 and not has_strong_opening(opening):
        return False

    return True


def overlap_ratio(a: ClipCandidate, b: ClipCandidate) -> float:
    overlap = max(0.0, min(a.end, b.end) - max(a.start, b.start))
    denominator = max(0.01, min(a.duration, b.duration))
    return overlap / denominator


def is_complete_clip_candidate(candidate: ClipCandidate, max_duration_seconds: float) -> bool:
    if candidate.duration > max_duration_seconds:
        return False

    if candidate.metadata.get("complete_discussion") is True:
        return has_usable_ending(last_sentence(candidate.text), candidate.text)

    features = candidate.metadata.get("heuristic", {})
    if isinstance(features, dict) and float(features.get("completion_score", 0.0)) >= 0.70:
        return has_usable_ending(last_sentence(candidate.text), candidate.text)

    return has_usable_ending(last_sentence(candidate.text), candidate.text)


def is_publishable_candidate(candidate: ClipCandidate) -> bool:
    if is_editorially_strong(candidate):
        return True

    features = candidate.metadata.get("heuristic", {})
    if not isinstance(features, dict):
        return candidate.score >= 86 and has_native_video_hook(candidate)

    hook_score = float(features.get("hook_score", 0.0))
    standalone_score = float(features.get("standalone_score", 0.0))
    tension_score = float(features.get("tension_score", 0.0))
    novelty_score = float(features.get("novelty_score", 0.0))
    emotion_score = float(features.get("emotion_score", 0.0))
    contrast_score = float(features.get("contrast_score", 0.0))
    action_score = float(features.get("action_score", 0.0))
    retention_score = float(features.get("retention_score", 0.0))
    insight_score = float(features.get("insight_score", 0.0))
    completion_score = float(features.get("completion_score", 0.0))
    whole_clip_score = float(features.get("whole_clip_score", max(retention_score, insight_score)))
    information_score = float(features.get("information_score", insight_score))
    entertainment_score = float(features.get("entertainment_score", 0.0))
    story_score = float(features.get("story_score", 0.0))
    coherence_score = float(features.get("coherence_score", 0.6))
    signal_count = int(features.get("signal_count", 0))
    filler_penalty = float(features.get("filler_penalty", 0.0))
    context_penalty = float(features.get("context_penalty", 0.0))
    generic_penalty = float(features.get("generic_penalty", 0.0))
    boredom_penalty = float(features.get("boredom_penalty", 0.0))

    strongest_trigger = max(
        tension_score,
        novelty_score,
        emotion_score,
        contrast_score,
        action_score,
    )
    content_value_score = max(information_score, entertainment_score, story_score)
    whole_clip_floor = (
        0.54
        if hook_score >= 0.90
        and completion_score >= 0.82
        and max(tension_score, contrast_score) >= 0.40
        and content_value_score >= 0.44
        else 0.58
    )
    has_clear_moment = (
        hook_score >= 0.68
        and retention_score >= 0.56
        and strongest_trigger >= 0.48
        and signal_count >= 3
        and whole_clip_score >= whole_clip_floor
        and content_value_score >= 0.44
    ) or (
        hook_score >= 0.82
        and strongest_trigger >= 0.42
        and signal_count >= 4
        and whole_clip_score >= whole_clip_floor
        and content_value_score >= 0.44
    ) or (
        retention_score >= 0.68
        and strongest_trigger >= 0.60
        and signal_count >= 4
        and whole_clip_score >= whole_clip_floor
        and content_value_score >= 0.44
    ) or (
        hook_score >= 0.80
        and insight_score >= 0.62
        and completion_score >= 0.82
        and strongest_trigger >= 0.38
        and signal_count >= 4
        and whole_clip_score >= whole_clip_floor
    )
    not_low_quality = (
        standalone_score >= 0.78
        and completion_score >= 0.70
        and whole_clip_score >= whole_clip_floor
        and content_value_score >= 0.44
        and coherence_score >= 0.42
        and has_native_video_hook(candidate)
        and filler_penalty < 0.24
        and context_penalty < 0.28
        and generic_penalty < 0.26
        and boredom_penalty < 0.32
    )
    return has_clear_moment and not_low_quality


def is_editorially_strong(candidate: ClipCandidate) -> bool:
    features = candidate.metadata.get("heuristic", {})
    if not isinstance(features, dict):
        return candidate.score >= 78

    hook_score = float(features.get("hook_score", 0.0))
    standalone_score = float(features.get("standalone_score", 0.0))
    tension_score = float(features.get("tension_score", 0.0))
    novelty_score = float(features.get("novelty_score", 0.0))
    contrast_score = float(features.get("contrast_score", 0.0))
    payoff_score = float(features.get("payoff_score", 0.0))
    action_score = float(features.get("action_score", 0.0))
    specificity_score = float(features.get("specificity_score", 0.0))
    arc_score = float(features.get("arc_score", 0.0))
    retention_score = float(features.get("retention_score", 0.0))
    insight_score = float(features.get("insight_score", 0.0))
    completion_score = float(features.get("completion_score", 0.0))
    whole_clip_score = float(features.get("whole_clip_score", max(retention_score, insight_score)))
    information_score = float(features.get("information_score", insight_score))
    entertainment_score = float(features.get("entertainment_score", 0.0))
    story_score = float(features.get("story_score", 0.0))
    coherence_score = float(features.get("coherence_score", 0.6))
    signal_count = int(features.get("signal_count", 0))
    filler_penalty = float(features.get("filler_penalty", 0.0))
    context_penalty = float(features.get("context_penalty", 0.0))
    generic_penalty = float(features.get("generic_penalty", 0.0))
    boredom_penalty = float(features.get("boredom_penalty", 0.0))
    content_value_score = max(information_score, entertainment_score, story_score)

    has_retention_trigger = (
        retention_score >= 0.64
        and max(tension_score, novelty_score, contrast_score) >= 0.46
        and signal_count >= 3
        and whole_clip_score >= 0.58
    )
    has_story_moment = (
        hook_score >= 0.78
        and retention_score >= 0.60
        and max(tension_score, novelty_score, contrast_score, action_score) >= 0.55
        and signal_count >= 4
        and arc_score >= 0.58
        and payoff_score >= 0.14
        and insight_score >= 0.30
        and whole_clip_score >= 0.58
        and content_value_score >= 0.44
    )
    has_watchable_arc = (
        arc_score >= 0.56
        and payoff_score >= 0.28
        and insight_score >= 0.38
        and completion_score >= 0.70
        and whole_clip_score >= 0.58
        and content_value_score >= 0.44
    ) or has_story_moment
    starts_cleanly = (
        hook_score >= 0.70
        and standalone_score >= 0.84
        and has_native_video_hook(candidate)
    )
    not_rambling = (
        filler_penalty < 0.22
        and context_penalty < 0.26
        and generic_penalty < 0.24
        and boredom_penalty < 0.30
        and coherence_score >= 0.42
        and specificity_score >= 0.12
    )

    return starts_cleanly and has_retention_trigger and has_watchable_arc and not_rambling


def has_native_video_hook(candidate: ClipCandidate) -> bool:
    opening_text = first_sentence(candidate.text)
    if not is_viable_clip_start(opening_text):
        return False

    opening = first_sentence(opening_text)
    opening_hook_score = HeuristicViralScorer._hook_score(tokenize(opening)[:20], opening)
    opening_moment_score = unit_moment_score(opening)
    features = candidate.metadata.get("heuristic", {})

    if isinstance(features, dict):
        heuristic_hook_score = float(features.get("hook_score", 0.0))
        retention_score = float(features.get("retention_score", 0.0))
        strongest_trigger = max(
            float(features.get("tension_score", 0.0)),
            float(features.get("novelty_score", 0.0)),
            float(features.get("emotion_score", 0.0)),
            float(features.get("contrast_score", 0.0)),
            float(features.get("action_score", 0.0)),
        )
        whole_clip_score = float(features.get("whole_clip_score", 0.0))
        content_value_score = max(
            float(features.get("information_score", 0.0)),
            float(features.get("entertainment_score", 0.0)),
            float(features.get("story_score", 0.0)),
        )
        if heuristic_hook_score >= 0.68 and retention_score >= 0.52 and strongest_trigger >= 0.36:
            return True
        if (
            is_meaningful_setup_start(opening)
            and whole_clip_score >= 0.68
            and content_value_score >= 0.55
            and retention_score >= 0.48
        ):
            return True

    return opening_hook_score >= 0.62 or opening_moment_score >= 0.92


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-zA-Z0-9']+", text.lower())


def normalize_spaces(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def build_title(text: str) -> str:
    cleaned = normalize_spaces(text)
    opening = first_sentence(cleaned).strip(" .")
    lower = opening.lower()

    if opening.endswith("?") or any(term in lower for term in ["kenapa", "mengapa", "why"]):
        title = opening
    elif any(term in lower for term in ["jangan", "stop", "never"]):
        title = opening
    elif re.search(r"\b(salah|gagal|kesalahan|mistake|wrong|fail)\b", lower):
        title = opening
    else:
        title = opening or cleaned[:70]

    title = title.strip()
    if len(title) > 68:
        title = title[:65].rstrip() + "..."
    return title


def build_caption(text: str) -> str:
    cleaned = normalize_spaces(text)
    if len(cleaned) <= 130:
        return cleaned
    return cleaned[:127].rstrip() + "..."


def build_hashtags(text: str) -> list[str]:
    tokens = [token for token in tokenize(text) if len(token) > 3 and token not in STOPWORDS]
    frequency: dict[str, int] = {}
    for token in tokens:
        frequency[token] = frequency.get(token, 0) + 1

    ranked = sorted(frequency, key=lambda token: (-frequency[token], token))[:4]
    topic_tags = [normalize_hashtag(token) for token in ranked]
    return ["#shorts", "#tiktok", "#reels", *topic_tags]


def normalize_hashtag(value: str) -> str:
    tag = re.sub(r"[^a-zA-Z0-9_]", "", value.strip().lstrip("#").lower())
    return f"#{tag}" if tag else "#shorts"


def extract_json_object(value: str) -> str:
    value = value.strip()
    if value.startswith("{") and value.endswith("}"):
        return value
    start = value.find("{")
    end = value.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("No JSON object found in LLM response.")
    return value[start : end + 1]


def extract_gemini_text(payload: dict[str, object]) -> str:
    candidates = payload.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("Gemini response did not include candidates.")

    parts: list[str] = []
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        content = candidate.get("content")
        if not isinstance(content, dict):
            continue
        raw_parts = content.get("parts")
        if not isinstance(raw_parts, list):
            continue
        for part in raw_parts:
            if isinstance(part, dict) and isinstance(part.get("text"), str):
                parts.append(part["text"])

    text = "".join(parts).strip()
    if not text:
        raise ValueError("Gemini response did not include text content.")
    return text
