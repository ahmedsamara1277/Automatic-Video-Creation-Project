#!/usr/bin/env python3
"""
📰 News (وضع الخبر العاجل)
===========================
تجميع الأخبار الأحدث عن موضوع ما من Google News RSS (مجاني بدون مفتاح)،
بناء مادة نصية من العناوين والمقالات، وجلب صور المقالات (og:image)
مع ملف إسناد المصادر وتحذير التراخيص قبل النشر.
"""

import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

from .research import USER_AGENT, fetch_page_text


def _detect_locale(topic: str) -> tuple[str, str, str]:
    if re.search(r"[\u0600-\u06FF]", topic):
        return "ar", "SA", "ar:SA"
    return "en-US", "US", "en-US:US"


def strip_html(raw: str) -> str:
    text = re.sub(r"(?s)<[^>]+>", " ", raw or "")
    return re.sub(r"\s+", " ", text).strip()


def fetch_news(topic: str, max_articles: int = 10) -> list[dict]:
    """أحدث أخبار الموضوع عبر Google News RSS: {title, link, source, date, snippet}."""
    hl, gl, ceid = _detect_locale(topic)
    url = (f"https://news.google.com/rss/search?q={urllib.parse.quote(topic)}"
           f"&hl={hl}&gl={gl}&ceid={ceid}")
    try:
        req = urllib.request.Request(url, headers=USER_AGENT)
        with urllib.request.urlopen(req, timeout=30) as resp:
            root = ET.fromstring(resp.read())
    except Exception:
        return []

    items = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not title or not link:
            continue
        items.append({
            "title": title,
            "link": link,
            "source": (item.findtext("source") or "").strip(),
            "date": (item.findtext("pubDate") or "").strip(),
            "snippet": strip_html(item.findtext("description") or ""),
        })
        if len(items) >= max_articles:
            break
    return items


def build_news_brief(topic: str, articles: list[dict], max_pages: int = 4) -> str:
    """مادة نصية للسكريبت: عناوين + مقتطفات + نص أفضل 4 مقالات كاملة."""
    parts = []
    for a in articles:
        line = f"{a['title']}. {a['snippet']}".strip()
        if line and line not in parts:
            parts.append(line)
    for a in articles[:max_pages]:
        text = fetch_page_text(a["link"], max_chars=6000)
        if text:
            parts.append(text)
    return f"{topic}.\n\n" + "\n\n".join(parts)


def _og_image_url(page_url: str) -> str:
    try:
        req = urllib.request.Request(page_url, headers=USER_AGENT)
        with urllib.request.urlopen(req, timeout=20) as resp:
            head = resp.read(300_000).decode("utf-8", errors="ignore")
    except Exception:
        return ""
    m = re.search(r'(?is)<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', head)
    if not m:
        m = re.search(r'(?is)<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', head)
    url = m.group(1) if m else ""
    if url.startswith("//"):
        url = "https:" + url
    return url


def collect_article_images(articles: list[dict], media_dir: Path, limit: int = 8) -> list[Path]:
    """تنزيل صور المقالات مع ملف إسناد المصادر (راجع الترخيص قبل النشر)."""
    media_dir.mkdir(parents=True, exist_ok=True)
    saved, credits = [], []
    for a in articles:
        if len(saved) >= limit:
            break
        img_url = _og_image_url(a["link"])
        if not img_url:
            continue
        ext = ".jpg"
        for known in (".jpg", ".jpeg", ".png", ".webp"):
            if known in img_url.lower():
                ext = known
                break
        dest = media_dir / f"news_{len(saved) + 1:02d}{ext}"
        try:
            req = urllib.request.Request(img_url, headers=USER_AGENT)
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read(15_000_000 + 1)
            if len(data) < 20_000 or len(data) > 15_000_000:
                continue
            dest.write_bytes(data)
            saved.append(dest)
            credits.append(f"{dest.name} | {a['source'] or a['link']} | {a['link']}")
        except Exception:
            continue
    if credits:
        (media_dir / "ATTRIBUTION.txt").write_text(
            "صور من مقالات إخبارية — راجع ترخيص كل مصدر قبل النشر التجاري:\n" + "\n".join(credits),
            encoding="utf-8",
        )
    return saved
