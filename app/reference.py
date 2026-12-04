#!/usr/bin/env python3
"""
🎥 Reference (وضع الفيديو المرجعي)
===================================
أخذ فيديو موجود (رابط يوتيوب أو غيره) واستخراج موضوعه وقصته مجاناً:
- yt-dlp (مفتوح المصدر، بدون مفتاح) لجلب العنوان والوصف والترجمة التلقائية.
- إن لم تتوفر ترجمة، يُستخدم الوصف + رابط المقال إن وُجد.
النتيجة نص خام يبني منه السكريبت فيديو احترافياً بنفس الموضوع.
"""

import re
from pathlib import Path

from .research import fetch_page_text


def _clean_vtt(raw: str) -> str:
    lines = []
    seen = set()
    for line in raw.splitlines():
        line = line.strip()
        if (not line or line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE"))
                or "-->" in line or re.fullmatch(r"\d+", line)):
            continue
        line = re.sub(r"<[^>]+>", "", line)
        if line and line not in seen:
            seen.add(line)
            lines.append(line)
    return " ".join(lines)


def _extract_with_ytdlp(url: str, project_dir: Path) -> str:
    try:
        import yt_dlp
    except ImportError:
        return ""

    project_dir.mkdir(parents=True, exist_ok=True)
    outtmpl = str(project_dir / "_ref_sub.%(ext)s")
    opts = {
        "skip_download": True,
        "writesubtitles": True,
        "writeautomaticsub": True,
        "subtitleslangs": ["en", "ar"],
        "subtitlesformat": "vtt/srt/best",
        "outtmpl": outtmpl,
        "quiet": True,
        "no_warnings": True,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
    except Exception:
        return ""

    parts = [info.get("title") or "", info.get("description") or ""]
    for sub_file in sorted(project_dir.glob("_ref_sub*.vtt")) + sorted(project_dir.glob("_ref_sub*.srt")):
        text = _clean_vtt(sub_file.read_text(encoding="utf-8", errors="ignore"))
        if text:
            parts.append(text)
        sub_file.unlink(missing_ok=True)
    return "\n\n".join(p for p in parts if p.strip())[:20000]


def extract_reference(ref: str, project_dir: Path) -> str:
    """استخراج مادة نصية من رابط الفيديو المرجعي (أو رابط مقال)."""
    ref = (ref or "").strip()
    if not ref:
        return ""
    if ref.startswith("http"):
        text = _extract_with_ytdlp(ref, project_dir)
        if text.strip():
            return text
        return fetch_page_text(ref, max_chars=12000)
    return ""
