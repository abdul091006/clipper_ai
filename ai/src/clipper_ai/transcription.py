from __future__ import annotations

from collections.abc import Callable
import logging
from pathlib import Path
import time

from .models import Transcript, TranscriptSegment, WordTimestamp

logger = logging.getLogger("clipper_ai.transcription")
TranscriptionProgress = Callable[[float | None, int], None]


class TranscriptionError(RuntimeError):
    """Raised when transcription fails."""


class FasterWhisperTranscriber:
    def __init__(
        self,
        model_size: str = "small",
        device: str = "auto",
        compute_type: str = "default",
    ) -> None:
        self.model_size = model_size
        self.device = device
        self.compute_type = compute_type

    def transcribe(
        self,
        media_path: Path,
        video_id: str,
        progress: TranscriptionProgress | None = None,
    ) -> Transcript:
        logger.info(
            "transcription started video_id=%s media_path=%s model=%s device=%s compute_type=%s",
            video_id,
            media_path,
            self.model_size,
            self.device,
            self.compute_type,
        )
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise TranscriptionError(
                "faster-whisper is not installed. Install dependencies with "
                "`python -m pip install -e .`."
            ) from exc

        try:
            model = WhisperModel(
                self.model_size,
                device=self.device,
                compute_type=self.compute_type,
            )
            raw_segments, info = model.transcribe(
                str(media_path),
                beam_size=5,
                best_of=5,
                temperature=0.0,
                vad_filter=True,
                vad_parameters={
                    "min_silence_duration_ms": 500,
                    "speech_pad_ms": 300,
                },
                word_timestamps=True,
                condition_on_previous_text=False,
                initial_prompt=(
                    "Transkripsi ucapan bahasa Indonesia secara akurat. "
                    "Pertahankan istilah Inggris umum, nama orang, nama produk, dan angka."
                ),
            )
        except Exception as exc:
            raise TranscriptionError(f"Failed to transcribe media: {exc}") from exc

        segments: list[TranscriptSegment] = []
        duration_seconds = (
            float(getattr(info, "duration")) if getattr(info, "duration", None) else None
        )
        logger.info(
            "transcription decoding started video_id=%s language=%s duration=%s",
            video_id,
            getattr(info, "language", None),
            duration_seconds,
        )

        last_progress_log = 0.0
        for index, segment in enumerate(raw_segments):
            words = clean_word_timestamps(
                [
                    WordTimestamp(
                        word=normalize_transcribed_word(word.word),
                        start=float(word.start),
                        end=float(word.end),
                    )
                    for word in (segment.words or [])
                    if word.word and word.start is not None and word.end is not None
                ],
                segment_start=float(segment.start),
                segment_end=float(segment.end),
            )
            segments.append(
                TranscriptSegment(
                    id=index,
                    start=float(segment.start),
                    end=float(segment.end),
                    text=segment.text.strip(),
                    words=words,
                )
            )
            last_progress_log = self._log_progress_if_due(
                video_id=video_id,
                segment_end=float(segment.end),
                segment_count=index + 1,
                duration_seconds=duration_seconds,
                last_progress_log=last_progress_log,
                progress=progress,
            )

        transcript = Transcript(
            video_id=video_id,
            language=getattr(info, "language", None),
            duration_seconds=duration_seconds,
            segments=segments,
        )
        logger.info(
            "transcription finished video_id=%s language=%s duration=%s segments=%s",
            video_id,
            transcript.language,
            transcript.duration_seconds,
            len(transcript.segments),
        )
        return transcript

    @staticmethod
    def _log_progress_if_due(
        video_id: str,
        segment_end: float,
        segment_count: int,
        duration_seconds: float | None,
        last_progress_log: float,
        progress: TranscriptionProgress | None,
    ) -> float:
        now = time.monotonic()
        if segment_count > 1 and now-last_progress_log < 15:
            return last_progress_log

        percent = 0.0
        if duration_seconds and duration_seconds > 0:
            percent = max(0.0, min(100.0, (segment_end / duration_seconds) * 100))

        logger.info(
            "transcription progress video_id=%s segments=%s audio_end=%.1f duration=%s percent=%.1f",
            video_id,
            segment_count,
            segment_end,
            duration_seconds,
            percent,
        )
        if progress:
            try:
                progress(segment_end if segment_end > 0 else None, segment_count)
            except Exception as exc:
                logger.warning(
                    "transcription progress callback failed video_id=%s error=%s",
                    video_id,
                    exc,
                )
        return now


def normalize_transcribed_word(word: str) -> str:
    return " ".join(word.replace("\n", " ").split()).strip()


def clean_word_timestamps(
    words: list[WordTimestamp],
    *,
    segment_start: float,
    segment_end: float,
) -> list[WordTimestamp]:
    cleaned: list[WordTimestamp] = []
    previous_end = max(0.0, segment_start)
    safe_segment_end = max(segment_end, segment_start + 0.1)

    for word in sorted(words, key=lambda item: (item.start, item.end)):
        text = normalize_transcribed_word(word.word)
        if not text:
            continue

        start = max(segment_start, min(word.start, safe_segment_end))
        end = max(start + 0.06, min(word.end, safe_segment_end))
        if end <= start:
            continue

        if start < previous_end:
            overlap = previous_end - start
            duration = end - start
            if overlap > duration * 0.55:
                start = previous_end
            else:
                start = max(start, previous_end - 0.03)
            if end <= start:
                end = min(safe_segment_end, start + 0.08)
        if end <= start:
            continue

        cleaned.append(WordTimestamp(word=text, start=start, end=end))
        previous_end = end

    return cleaned
