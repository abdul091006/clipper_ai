from __future__ import annotations

from dataclasses import dataclass
import logging
from pathlib import Path
import shutil
import subprocess


logger = logging.getLogger("clipper_ai.editing.focus")


@dataclass(frozen=True)
class FocusPoint:
    time: float
    x: float
    confidence: float


@dataclass(frozen=True)
class SkinBlob:
    center_x: float
    center_y: float
    width: float
    height: float
    area: int
    average_skin: float
    average_motion: float
    score: float


class SpeakerFocusAnalyzer:
    def __init__(
        self,
        ffmpeg: str = "ffmpeg",
        frame_width: int = 240,
        sample_interval_seconds: float = 2.0,
        max_frames: int = 72,
    ) -> None:
        self.ffmpeg = ffmpeg
        self.frame_width = frame_width
        self.sample_interval_seconds = sample_interval_seconds
        self.max_frames = max_frames

    def analyze(
        self,
        media_path: Path,
        start_seconds: float,
        duration_seconds: float,
        source_width: int | None,
        source_height: int | None,
    ) -> list[FocusPoint]:
        if not source_width or not source_height:
            return []
        if source_width <= source_height:
            return []
        if shutil.which(self.ffmpeg) is None:
            logger.warning("speaker focus skipped because ffmpeg is unavailable")
            return []

        frame_height = even_int(self.frame_width * source_height / max(1, source_width))
        frame_size = self.frame_width * frame_height * 3
        if frame_size <= 0:
            return []

        sample_duration = min(duration_seconds, self.sample_interval_seconds * self.max_frames)
        process = subprocess.run(
            [
                self.ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-ss",
                f"{start_seconds:.3f}",
                "-i",
                str(media_path),
                "-t",
                f"{sample_duration:.3f}",
                "-vf",
                f"fps=1/{self.sample_interval_seconds:.3f},"
                f"scale={self.frame_width}:{frame_height},format=rgb24",
                "-frames:v",
                str(self.max_frames),
                "-f",
                "rawvideo",
                "pipe:1",
            ],
            capture_output=True,
            check=False,
        )
        if process.returncode != 0 or not process.stdout:
            error = process.stderr.decode("utf-8", errors="replace").strip()
            logger.warning("speaker focus skipped path=%s error=%s", media_path, error or "no frames")
            return []

        frames = [
            process.stdout[index : index + frame_size]
            for index in range(0, len(process.stdout), frame_size)
            if len(process.stdout[index : index + frame_size]) == frame_size
        ]
        points: list[FocusPoint] = []
        previous_frame: bytes | None = None
        previous_x = 0.5

        for index, frame in enumerate(frames):
            x, confidence = self._frame_focus(
                frame,
                previous_frame,
                self.frame_width,
                frame_height,
                previous_x=previous_x,
            )
            if confidence < 0.08:
                x = previous_x
            else:
                alpha = 0.78 if confidence >= 0.32 else 0.48
                x = previous_x * (1.0 - alpha) + x * alpha
            previous_x = x
            previous_frame = frame
            points.append(
                FocusPoint(
                    time=min(duration_seconds, index * self.sample_interval_seconds),
                    x=max(0.0, min(1.0, x)),
                    confidence=confidence,
                )
            )

        logger.info(
            "speaker focus analyzed path=%s start=%.2f duration=%.2f points=%s",
            media_path,
            start_seconds,
            duration_seconds,
            [
                {
                    "time": round(point.time, 2),
                    "x": round(point.x, 3),
                    "confidence": round(point.confidence, 3),
                }
                for point in points[:8]
            ],
        )
        return simplify_focus_points(points)

    @staticmethod
    def _frame_focus(
        frame: bytes,
        previous_frame: bytes | None,
        width: int,
        height: int,
        previous_x: float = 0.5,
    ) -> tuple[float, float]:
        pixel_count = width * height
        lumas = bytearray(pixel_count)
        skin_scores = [0.0] * pixel_count
        luma_total = 0.0

        for pixel_index in range(pixel_count):
            base = pixel_index * 3
            r = frame[base]
            g = frame[base + 1]
            b = frame[base + 2]
            luma = int(0.2126 * r + 0.7152 * g + 0.0722 * b)
            lumas[pixel_index] = luma
            luma_total += luma
            skin_scores[pixel_index] = skin_likelihood(r, g, b)

        mean_luma = luma_total / max(1, pixel_count)
        blob = detect_primary_skin_blob(
            skin_scores,
            lumas,
            previous_frame,
            width,
            height,
            previous_x,
        )
        fallback_x, fallback_confidence = column_focus(
            frame,
            previous_frame,
            lumas,
            mean_luma,
            skin_scores,
            width,
            height,
        )
        if blob is None:
            return fallback_x, fallback_confidence * 0.72

        blob_confidence = clamp(blob.score, 0.0, 1.0)
        if blob_confidence < 0.20:
            blended_x = blob.center_x * 0.58 + fallback_x * 0.42
            return blended_x, max(blob_confidence, fallback_confidence * 0.55)
        return blob.center_x, blob_confidence


def column_focus(
    frame: bytes,
    previous_frame: bytes | None,
    lumas: bytearray,
    mean_luma: float,
    skin_scores: list[float],
    width: int,
    height: int,
) -> tuple[float, float]:
    column_scores = [0.0] * width
    for y in range(height):
        y_norm = (y + 0.5) / max(1, height)
        if y_norm < 0.08 or y_norm > 0.78:
            vertical_weight = 0.12
        elif y_norm < 0.18:
            vertical_weight = 0.64
        else:
            vertical_weight = 1.0
        face_band_bonus = 1.0 + max(0.0, 1.0 - abs(y_norm - 0.34) / 0.22) * 0.65

        for x in range(width):
            pixel_index = y * width + x
            base = pixel_index * 3
            luma = lumas[pixel_index]
            contrast = abs(luma - mean_luma) / 255.0
            skin = skin_scores[pixel_index]
            motion = 0.0
            if previous_frame is not None:
                motion = abs(luma - previous_luma(previous_frame, base)) / 255.0

            score = vertical_weight * face_band_bonus * (
                skin * 1.55 + motion * 0.42 + contrast * 0.18 + (luma / 255.0) * 0.03
            )
            column_scores[x] += score

    total_score = sum(column_scores)
    if total_score <= 0:
        return 0.5, 0.0

    focus_x = sum(((index + 0.5) / width) * score for index, score in enumerate(column_scores))
    focus_x /= total_score
    confidence = min(1.0, total_score / max(1.0, width * height * 0.20))
    return focus_x, confidence


def detect_primary_skin_blob(
    skin_scores: list[float],
    lumas: bytearray,
    previous_frame: bytes | None,
    width: int,
    height: int,
    previous_x: float,
) -> SkinBlob | None:
    pixel_count = width * height
    visited = bytearray(pixel_count)
    min_area = max(10, int(pixel_count * 0.00055))
    best: SkinBlob | None = None

    for start_index, skin in enumerate(skin_scores):
        if visited[start_index] or skin < 0.24:
            continue

        y = start_index // width
        y_norm = (y + 0.5) / max(1, height)
        if y_norm < 0.08 or y_norm > 0.74:
            continue

        blob = flood_skin_blob(
            start_index,
            skin_scores,
            lumas,
            previous_frame,
            visited,
            width,
            height,
        )
        if blob.area < min_area:
            continue
        if blob.width > 0.46 or blob.height > 0.58:
            continue
        if blob.center_y > 0.68:
            continue

        continuity_bonus = max(0.0, 1.0 - abs(blob.center_x - previous_x) / 0.34) * 0.18
        face_band = max(0.0, 1.0 - abs(blob.center_y - 0.34) / 0.28)
        size_score = min(1.0, blob.area / max(1.0, pixel_count * 0.018))
        aspect_score = 1.0 - min(1.0, abs((blob.width / max(0.01, blob.height)) - 0.72) / 1.2)
        score = (
            blob.average_skin * 0.34
            + size_score * 0.22
            + face_band * 0.18
            + aspect_score * 0.08
            + min(0.18, blob.average_motion * 0.75)
            + continuity_bonus
        )
        candidate = SkinBlob(
            center_x=blob.center_x,
            center_y=blob.center_y,
            width=blob.width,
            height=blob.height,
            area=blob.area,
            average_skin=blob.average_skin,
            average_motion=blob.average_motion,
            score=score,
        )
        if best is None or candidate.score > best.score:
            best = candidate

    return best


def flood_skin_blob(
    start_index: int,
    skin_scores: list[float],
    lumas: bytearray,
    previous_frame: bytes | None,
    visited: bytearray,
    width: int,
    height: int,
) -> SkinBlob:
    stack = [start_index]
    visited[start_index] = 1
    min_x = width
    max_x = 0
    min_y = height
    max_y = 0
    area = 0
    weighted_x = 0.0
    weighted_y = 0.0
    total_weight = 0.0
    skin_total = 0.0
    motion_total = 0.0

    while stack:
        index = stack.pop()
        y, x = divmod(index, width)
        skin = skin_scores[index]
        area += 1
        min_x = min(min_x, x)
        max_x = max(max_x, x)
        min_y = min(min_y, y)
        max_y = max(max_y, y)
        weight = max(0.01, skin)
        weighted_x += (x + 0.5) * weight
        weighted_y += (y + 0.5) * weight
        total_weight += weight
        skin_total += skin
        if previous_frame is not None:
            base = index * 3
            motion_total += abs(lumas[index] - previous_luma(previous_frame, base)) / 255.0

        for neighbor in neighbor_indexes(x, y, width, height):
            if visited[neighbor] or skin_scores[neighbor] < 0.24:
                continue
            neighbor_y = neighbor // width
            y_norm = (neighbor_y + 0.5) / max(1, height)
            if y_norm < 0.08 or y_norm > 0.74:
                continue
            visited[neighbor] = 1
            stack.append(neighbor)

    if total_weight <= 0:
        center_x = ((min_x + max_x + 1) / 2) / max(1, width)
        center_y = ((min_y + max_y + 1) / 2) / max(1, height)
    else:
        center_x = weighted_x / total_weight / max(1, width)
        center_y = weighted_y / total_weight / max(1, height)

    return SkinBlob(
        center_x=center_x,
        center_y=center_y,
        width=(max_x - min_x + 1) / max(1, width),
        height=(max_y - min_y + 1) / max(1, height),
        area=area,
        average_skin=skin_total / max(1, area),
        average_motion=motion_total / max(1, area),
        score=0.0,
    )


def neighbor_indexes(x: int, y: int, width: int, height: int) -> tuple[int, ...]:
    neighbors: list[int] = []
    if x > 0:
        neighbors.append(y * width + x - 1)
    if x + 1 < width:
        neighbors.append(y * width + x + 1)
    if y > 0:
        neighbors.append((y - 1) * width + x)
    if y + 1 < height:
        neighbors.append((y + 1) * width + x)
    return tuple(neighbors)


def clamp(value: float, lower: float, upper: float) -> float:
    return max(lower, min(upper, value))


def skin_likelihood(r: int, g: int, b: int) -> float:
    maximum = max(r, g, b)
    minimum = min(r, g, b)
    if r < 45 or g < 30 or b < 18:
        return 0.0
    if maximum - minimum < 12:
        return 0.0
    if r < b or r < g * 0.72:
        return 0.0
    if g < b * 0.72:
        return 0.0
    warmth = ((r - b) / 90.0) + ((maximum - minimum) / 190.0)
    balanced_skin = 1.0 - min(1.0, abs((r - g) - 46) / 85.0)
    return min(1.0, max(0.0, warmth * 0.78 + balanced_skin * 0.22))


def previous_luma(frame: bytes, base: int) -> int:
    r = frame[base]
    g = frame[base + 1]
    b = frame[base + 2]
    return int(0.2126 * r + 0.7152 * g + 0.0722 * b)


def simplify_focus_points(points: list[FocusPoint]) -> list[FocusPoint]:
    if len(points) <= 1:
        return points

    simplified = [points[0]]
    for point in points[1:]:
        previous = simplified[-1]
        if abs(point.x - previous.x) < 0.025 and point.time - previous.time < 6:
            continue
        simplified.append(point)
    if simplified[-1] != points[-1]:
        simplified.append(points[-1])
    return simplified


def even_int(value: float) -> int:
    rounded = int(round(value))
    return rounded if rounded % 2 == 0 else rounded + 1
