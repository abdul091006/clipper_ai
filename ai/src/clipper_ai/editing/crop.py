from __future__ import annotations

from collections.abc import Sequence

from .focus import FocusPoint


def build_portrait_filter(
    width: int,
    height: int,
    source_width: int | None = None,
    source_height: int | None = None,
    focus_points: Sequence[FocusPoint] | None = None,
) -> str:
    if source_width and source_height:
        source_ratio = source_width / max(1, source_height)
        target_ratio = width / max(1, height)
        if source_ratio > target_ratio * 1.35:
            return build_speaker_focus_portrait_filter(
                width,
                height,
                source_width,
                source_height,
                focus_points or [],
            )

    return (
        f"scale={width}:{height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1"
    )


def build_speaker_focus_portrait_filter(
    width: int,
    height: int,
    source_width: int,
    source_height: int,
    focus_points: Sequence[FocusPoint],
) -> str:
    scaled_width = even_int(height * source_width / max(1, source_height))
    max_x = max(0, scaled_width - width)
    x_expression = build_focus_x_expression(width, scaled_width, max_x, focus_points)
    return (
        f"scale=-2:{height},"
        f"crop={width}:{height}:x='{x_expression}':y=0,"
        "setsar=1"
    )


def build_safe_portrait_fallback_filter(width: int, height: int) -> str:
    return (
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=0x111111,"
        "setsar=1"
    )


def even_int(value: float) -> int:
    rounded = int(round(value))
    return rounded if rounded % 2 == 0 else rounded + 1


def build_focus_x_expression(
    crop_width: int,
    scaled_width: int,
    max_x: int,
    focus_points: Sequence[FocusPoint],
) -> str:
    if max_x <= 0:
        return "0"

    points = normalize_focus_points(crop_width, scaled_width, max_x, focus_points)
    if len(points) <= 1:
        return f"{points[0][1]:.2f}"

    expression = f"{points[-1][1]:.2f}"
    for index in range(len(points) - 2, -1, -1):
        start_time, start_x = points[index]
        end_time, end_x = points[index + 1]
        span = max(0.1, end_time - start_time)
        u = f"((t-{start_time:.3f})/{span:.3f})"
        segment = (
            f"({start_x:.2f}+({end_x:.2f}-{start_x:.2f})*"
            f"{u}*{u}*(3-2*{u}))"
        )
        expression = f"if(lt(t,{end_time:.3f}),{segment},{expression})"

    first_time, first_x = points[0]
    if first_time > 0:
        expression = f"if(lt(t,{first_time:.3f}),{first_x:.2f},{expression})"
    return expression


def normalize_focus_points(
    crop_width: int,
    scaled_width: int,
    max_x: int,
    focus_points: Sequence[FocusPoint],
) -> list[tuple[float, float]]:
    if not focus_points:
        return [(0.0, max_x / 2)]

    normalized: list[tuple[float, float]] = []
    previous_x = max_x / 2
    for point in focus_points:
        target_x = point.x * scaled_width - crop_width / 2
        clamped_x = max(0.0, min(float(max_x), target_x))
        if point.confidence < 0.18:
            clamped_x = previous_x * 0.72 + clamped_x * 0.28
        elif abs(clamped_x - previous_x) > crop_width * 0.72 and point.confidence < 0.42:
            clamped_x = previous_x * 0.52 + clamped_x * 0.48
        previous_x = clamped_x
        normalized.append((max(0.0, point.time), clamped_x))

    normalized.sort(key=lambda item: item[0])
    return dedupe_focus_points(normalized)


def dedupe_focus_points(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    deduped: list[tuple[float, float]] = []
    for time, x in points:
        if deduped and abs(time - deduped[-1][0]) < 0.05:
            deduped[-1] = (time, x)
            continue
        deduped.append((time, x))
    return deduped or [(0.0, 0.0)]
