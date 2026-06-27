from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import textwrap

from ..config import SubtitleConfig
from ..models import ClipCandidate, Transcript, WordTimestamp
from ..utils import seconds_to_ass_time


@dataclass(frozen=True)
class SubtitleChunk:
    start: float
    end: float
    words: list[str]


def write_ass_subtitles(
    path: Path,
    transcript: Transcript,
    candidate: ClipCandidate,
    config: SubtitleConfig,
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    words = collect_words_for_clip(transcript, candidate.start, candidate.end)
    if not words:
        words = approximate_words(candidate.text, candidate.duration)

    chunks = clamp_chunks(chunk_words(words, config), candidate.duration)
    lines = build_ass_header(config)

    for chunk in chunks:
        text = wrap_ass_text(format_caption(" ".join(chunk.words)), width=18)
        styled_text = "{\\fad(20,40)}" + ass_escape(text)
        lines.append(make_dialogue(chunk.start, chunk.end, "Caption", styled_text))

    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def collect_words_for_clip(
    transcript: Transcript,
    start: float,
    end: float,
) -> list[WordTimestamp]:
    words: list[WordTimestamp] = []
    clip_duration = max(0.1, end - start)
    for segment in transcript.segments:
        if segment.end < start or segment.start > end:
            continue
        if segment.words:
            for word in segment.words:
                word_duration = max(0.01, word.end - word.start)
                overlap_start = max(word.start, start)
                overlap_end = min(word.end, end)
                overlap_duration = overlap_end - overlap_start
                minimum_overlap = min(0.08, word_duration * 0.35)
                if overlap_duration < minimum_overlap:
                    continue
                relative_start = max(0.0, overlap_start - start)
                relative_end = min(clip_duration, overlap_end - start)
                if relative_end <= relative_start:
                    relative_end = min(clip_duration, relative_start + 0.25)
                if relative_end <= relative_start:
                    continue
                words.append(
                    WordTimestamp(
                        word=word.word.strip(),
                        start=relative_start,
                        end=relative_end,
                    )
                )
        else:
            words.extend(
                approximate_words_for_segment_overlap(
                    segment.text,
                    segment.start,
                    segment.end,
                    start,
                    end,
                )
            )
    return normalize_subtitle_words(
        sorted([word for word in words if word.word], key=lambda word: word.start),
        clip_duration,
    )


def approximate_words(text: str, duration: float, offset: float = 0.0) -> list[WordTimestamp]:
    tokens = [token for token in text.split() if token.strip()]
    if not tokens:
        return []
    step = max(0.25, duration / len(tokens))
    return [
        WordTimestamp(
            word=token.strip(),
            start=offset + index * step,
            end=offset + min(duration, (index + 1) * step),
        )
        for index, token in enumerate(tokens)
    ]


def approximate_words_for_segment_overlap(
    text: str,
    segment_start: float,
    segment_end: float,
    clip_start: float,
    clip_end: float,
) -> list[WordTimestamp]:
    segment_duration = max(0.1, segment_end - segment_start)
    clip_duration = max(0.1, clip_end - clip_start)
    absolute_words = approximate_words(text, segment_duration, offset=segment_start)
    relative_words: list[WordTimestamp] = []

    for word in absolute_words:
        if word.end < clip_start or word.start > clip_end:
            continue

        relative_start = max(0.0, word.start - clip_start)
        relative_end = min(clip_duration, word.end - clip_start)
        if relative_end <= relative_start:
            continue

        relative_words.append(
            WordTimestamp(
                word=word.word,
                start=relative_start,
                end=relative_end,
            )
        )

    return relative_words


def chunk_words(words: list[WordTimestamp], config: SubtitleConfig) -> list[SubtitleChunk]:
    chunks: list[SubtitleChunk] = []
    current: list[WordTimestamp] = []

    for word in words:
        if not current:
            current = [word]
            continue

        projected_duration = word.end - current[0].start
        previous_word = current[-1].word
        should_flush = (
            len(current) >= config.max_words_per_caption
            or projected_duration > config.max_caption_seconds
            or word.start - current[-1].end > 0.55
            or previous_word.endswith((".", "?", "!"))
        )

        if should_flush:
            chunks.append(to_chunk(current))
            current = [word]
        else:
            current.append(word)

    if current:
        chunks.append(to_chunk(current))

    return chunks


def to_chunk(words: list[WordTimestamp]) -> SubtitleChunk:
    start = max(0.0, words[0].start - 0.03)
    end = max(words[-1].end + 0.04, start + 0.55)
    return SubtitleChunk(start=start, end=end, words=[word.word for word in words])


def normalize_subtitle_words(
    words: list[WordTimestamp],
    duration: float,
) -> list[WordTimestamp]:
    normalized: list[WordTimestamp] = []
    previous_end = 0.0
    safe_duration = max(0.1, duration)

    for word in words:
        text = re.sub(r"\s+", " ", word.word).strip()
        if not text:
            continue

        start = max(0.0, min(word.start, safe_duration))
        end = max(start + 0.06, min(word.end, safe_duration))
        if start < previous_end:
            start = max(0.0, previous_end - 0.02)
            if end <= start:
                end = min(safe_duration, start + 0.08)
        if end <= start:
            continue

        normalized.append(WordTimestamp(word=text, start=start, end=end))
        previous_end = end

    return normalized


def clamp_chunks(chunks: list[SubtitleChunk], duration: float) -> list[SubtitleChunk]:
    safe_duration = max(0.1, duration)
    clamped: list[SubtitleChunk] = []
    for chunk in chunks:
        start = max(0.0, min(chunk.start, safe_duration))
        if start >= safe_duration:
            continue
        end = min(safe_duration, max(chunk.end, start + 0.2))
        if end <= start:
            continue
        clamped.append(SubtitleChunk(start=start, end=end, words=chunk.words))
    return clamped


def build_ass_header(config: SubtitleConfig) -> list[str]:
    return [
        "[Script Info]",
        "ScriptType: v4.00+",
        "WrapStyle: 0",
        "ScaledBorderAndShadow: yes",
        f"PlayResX: {config.play_res_x}",
        f"PlayResY: {config.play_res_y}",
        "",
        "[V4+ Styles]",
        (
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, "
            "OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, "
            "ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, "
            "Alignment, MarginL, MarginR, MarginV, Encoding"
        ),
        (
            "Style: Caption,Arial,62,&H00FFFFFF,&H00FFFFFF,&H00101010,&H90000000,"
            "-1,0,0,0,100,100,0,0,1,5,2,2,130,130,385,1"
        ),
        (
            "Style: Title,Arial,72,&H00FFFFFF,&H00FFFFFF,&H00101010,&H90000000,"
            "-1,0,0,0,100,100,0,0,1,6,2,8,95,95,140,1"
        ),
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]


def make_dialogue(start: float, end: float, style: str, text: str) -> str:
    return (
        "Dialogue: 0,"
        f"{seconds_to_ass_time(start)},{seconds_to_ass_time(end)},"
        f"{style},,0,0,0,,{text}"
    )


def format_caption(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text).strip()
    return cleaned.upper()


def wrap_ass_text(text: str, width: int) -> str:
    wrapped = textwrap.wrap(text, width=width, max_lines=2, placeholder="...")
    return "\\N".join(wrapped) if wrapped else ""


def ass_escape(text: str) -> str:
    newline_token = "__ASS_NEWLINE__"
    text = text.replace("\\N", newline_token).replace("\n", newline_token)
    return (
        text.replace("\\", "\\\\")
        .replace("{", "\\{")
        .replace("}", "\\}")
        .replace(newline_token, "\\N")
        .strip()
    )
