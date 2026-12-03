#!/usr/bin/env python3
"""
📚 Research (المعلومات الموثقة)
===============================
جمع معلومات موثقة عن الموضوع من ويكيبيديا وجلب نص الصفحات المرفقة،
بدون أي مفاتيح API، لتغذية مولّد السكريبت بمادة حقيقية قابلة للتحقق.
"""

import html
import json
import re
import urllib.parse
import urllib.request

USER_AGENT = {"User-Agent": "AI-Video-Factory/1.0 (documentary automation; educational)"}

ARABIC_RE = re.compile(r"[\u0600-\u06FF]")


def _get_json(url: str, timeout: int = 30) -> dict:
    req = urllib.request.Request(url, headers=USER_AGENT)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def search_title(topic: str, lang: str = "en") -> str:
    """أقرب عنوان مقال على ويكيبيديا للموضوع المكتوب حرّاً."""
    try:
        data = _get_json(
            f"https://{lang}.wikipedia.org/w/api.php?action=opensearch&format=json"
            f"&limit=1&search={urllib.parse.quote(topic)}"
        )
        hits = data[1]
        return hits[0] if hits else topic
    except Exception:
        return topic


def fetch_extract(title: str, lang: str = "en", max_chars: int = 14000) -> dict | None:
    """النص الموسّعي الكامل (Plain text) لمقال ويكيبيديا."""
    params = urllib.parse.urlencode({
        "action": "query", "format": "json", "prop": "extracts",
        "explaintext": "1", "redirects": "1", "titles": title,
    })
    try:
        data = _get_json(f"https://{lang}.wikipedia.org/w/api.php?{params}")
    except Exception:
        return None
    pages = data.get("query", {}).get("pages", {})
    for page in pages.values():
        extract = (page.get("extract") or "").strip()
        if extract:
            title = page.get("title", title)
            return {
                "title": title,
                "extract": extract[:max_chars],
                "url": f"https://{lang}.wikipedia.org/wiki/{urllib.parse.quote(title.replace(' ', '_'))}",
                "lang": lang,
            }
    return None


def fetch_page_text(url: str, max_chars: int = 12000) -> str:
    """استخلاص نص مقروء من صفحة ويب أدخلها المستخدم كمصدر إضافي."""
    try:
        req = urllib.request.Request(url, headers=USER_AGENT)
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
    except Exception:
        return ""
    raw = re.sub(r"(?is)<(script|style|nav|header|footer|aside)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    text = html.unescape(raw)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    lines = [ln.strip() for ln in text.splitlines() if len(ln.strip()) > 40]
    return "\n".join(lines)[:max_chars]


def research_topic(topic: str, extra_urls: list[str] | None = None) -> dict | None:
    """تجميع المادة الموثقة: مقال ويكيبيديا + نصوص الروابط المدخلة."""
    topic = (topic or "").strip()
    if not topic:
        return None

    lang = "ar" if ARABIC_RE.search(topic) else "en"
    result = fetch_extract(search_title(topic, lang), lang)
    if result is None and lang == "ar":
        result = fetch_extract(search_title(topic, "en"), "en")
    if result is None:
        result = {"title": topic, "extract": "", "url": "", "lang": lang}

    sources = [result["url"]] if result["url"] else []
    for url in (extra_urls or []):
        text = fetch_page_text(url)
        if text:
            result["extract"] = (result["extract"] + "\n\n" + text)[:20000]
            sources.append(url)
    result["sources"] = sources
    return result
