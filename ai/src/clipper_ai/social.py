from __future__ import annotations

from dataclasses import dataclass, asdict
import re

from .models import ClipCandidate
from .scoring import build_caption, build_hashtags, build_title, normalize_hashtag, normalize_spaces


@dataclass(frozen=True)
class UploadPackage:
    title: str
    caption: str
    hashtags: list[str]
    text: str

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


def build_upload_package(candidate: ClipCandidate) -> UploadPackage:
    title = normalize_spaces(candidate.title or build_title(candidate.text))
    caption = build_upload_caption(candidate, title)
    hashtags = build_upload_hashtags(candidate)
    hashtag_line = " ".join(hashtags)
    upload_text = "\n\n".join(part for part in [caption, hashtag_line] if part)

    return UploadPackage(
        title=title,
        caption=caption,
        hashtags=hashtags,
        text=upload_text,
    )


def apply_upload_package(candidate: ClipCandidate) -> UploadPackage:
    package = build_upload_package(candidate)
    candidate.title = package.title
    candidate.caption = package.caption
    candidate.hashtags = package.hashtags
    candidate.metadata["upload"] = package.to_dict()
    candidate.metadata["upload_text"] = package.text
    return package


def build_upload_caption(candidate: ClipCandidate, title: str) -> str:
    base = normalize_spaces(candidate.caption or "")
    if not base or looks_like_transcript_excerpt(base, candidate.text):
        base = build_caption(candidate.text)

    hook = strip_terminal_punctuation(title)
    if hook and not base.lower().startswith(hook.lower()[: max(8, min(24, len(hook)))]):
        base = f"{hook}. {base}"

    if candidate.score >= 78:
        closer = "Bagian ini kuat banget buat diposting ulang."
    elif any("konflik" in reason.lower() or "twist" in reason.lower() for reason in candidate.reasons):
        closer = "Momen ini punya konflik dan payoff yang bikin orang lanjut nonton."
    else:
        closer = "Simpan bagian ini kalau kamu mau ambil insight-nya."

    caption = normalize_spaces(f"{base} {closer}")
    caption = remove_hashtags(caption)
    if len(caption) > 260:
        caption = caption[:257].rstrip() + "..."
    return caption


def build_upload_hashtags(candidate: ClipCandidate) -> list[str]:
    tags = [
        "#shorts",
        "#ytshorts",
        "#tiktok",
        "#reels",
        "#fyp",
    ]
    tags.extend(candidate.hashtags or [])
    tags.extend(build_hashtags(candidate.text))

    normalized: list[str] = []
    seen: set[str] = set()
    for tag in tags:
        clean = normalize_hashtag(tag)
        if clean in seen:
            continue
        seen.add(clean)
        normalized.append(clean)
        if len(normalized) >= 10:
            break
    return normalized


def looks_like_transcript_excerpt(caption: str, text: str) -> bool:
    cleaned_caption = normalize_spaces(caption).lower()
    cleaned_text = normalize_spaces(text).lower()
    return bool(cleaned_caption and cleaned_caption[:90] in cleaned_text)


def strip_terminal_punctuation(value: str) -> str:
    return normalize_spaces(value).rstrip(" .!?")


def remove_hashtags(value: str) -> str:
    return normalize_spaces(re.sub(r"#\w+", "", value))
