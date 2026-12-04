#!/usr/bin/env python3
"""
🖼️ Media (جامع الوسائط الموحّد)
================================
بحث وتنزيل صور ومقاطع مناسبة لكل مشهد من مصادر مجانية:
- Wikimedia Commons (بدون مفتاح): صور + فيديو أرشيفي.
- Openverse (بدون مفتاح): صور محتوى حر CC.
- Internet Archive (بدون مفتاح): فيديو أرشيفي.
- Pexels / Pixabay (اختياري بمفاتيح مجانية): جودة احترافية.
مع منع التكرار (SHA-256)، حدود حجم، وحدود معدل لكل مصدر.
"""

import hashlib
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

USER_AGENT = {"User-Agent": "AI-Video-Factory/1.0 (documentary automation; educational)"}

RATE_LIMITS = {"api.openverse.org": 2.0, "commons.wikimedia.org": 1.0, "archive.org": 1.0}
_LAST_REQ: dict[str, float] = {}
_LOCK = threading.Lock()

MAX_FILE_BYTES = 60_000_000
MIN_IMAGE_BYTES = 20_000
MIN_VIDEO_BYTES = 300_000


def _get_json(url: str, headers: dict | None = None, retries: int = 3) -> dict:
    hdrs = dict(USER_AGENT)
    if headers:
        hdrs.update(headers)
    host = urllib.parse.urlparse(url).netloc
    for attempt in range(1, retries + 1):
        try:
            with _LOCK:
                wait = RATE_LIMITS.get(host, 0.4) - (time.time() - _LAST_REQ.get(host, 0.0))
                if wait > 0:
                    time.sleep(wait)
                _LAST_REQ[host] = time.time()
            req = urllib.request.Request(url, headers=hdrs)
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode("utf-8", errors="ignore"))
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < retries:
                time.sleep(15 * attempt)
            else:
                return {}
        except Exception:
            if attempt == retries:
                return {}
            time.sleep(2 * attempt)
    return {}


def search_wikimedia_images(query: str, per_query: int) -> list[dict]:
    params = urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"filetype:bitmap {query}", "gsrlimit": min(per_query, 50),
        "gsrnamespace": "6", "prop": "imageinfo", "iiprop": "url|size", "iiurlwidth": "1920",
    })
    pages = _get_json(f"https://commons.wikimedia.org/w/api.php?{params}").get("query", {}).get("pages", {})
    out = []
    for page in pages.values():
        infos = page.get("imageinfo", [])
        if not infos:
            continue
        url = infos[0].get("thumburl") or infos[0].get("url") or ""
        if url:
            out.append({"url": url, "kind": "image", "ext": ".jpg",
                        "width": infos[0].get("width") or 0, "height": infos[0].get("height") or 0})
    return out


def search_wikimedia_videos(query: str, per_query: int) -> list[dict]:
    params = urllib.parse.urlencode({
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f"filetype:video {query}", "gsrlimit": min(per_query, 50),
        "gsrnamespace": "6", "prop": "imageinfo", "iiprop": "url|size",
    })
    pages = _get_json(f"https://commons.wikimedia.org/w/api.php?{params}").get("query", {}).get("pages", {})
    out = []
    for page in pages.values():
        infos = page.get("imageinfo", [])
        if not infos:
            continue
        url = infos[0].get("url") or ""
        if url.lower().endswith((".webm", ".ogv", ".mp4")):
            out.append({"url": url, "kind": "video", "ext": Path(url).suffix.lower() or ".webm",
                        "width": infos[0].get("width") or 0, "height": infos[0].get("height") or 0})
    return out


def search_openverse_images(query: str, per_query: int) -> list[dict]:
    url = ("https://api.openverse.org/v1/images/?format=json"
           f"&q={urllib.parse.quote(query)}&page_size={min(per_query, 50)}"
           "&size=large&license_type=all-cc")
    out = []
    for item in _get_json(url).get("results", []):
        u = item.get("url") or ""
        if u:
            out.append({"url": u, "kind": "image", "ext": ".jpg",
                        "width": item.get("width") or 0, "height": item.get("height") or 0})
    return out


def search_archive_videos(query: str, per_query: int) -> list[dict]:
    q = urllib.parse.quote(f"({query}) AND mediatype:movies")
    data = _get_json(
        f"https://archive.org/advancedsearch.php?q={q}&fl[]=identifier&rows={min(per_query, 20)}&page=1&output=json"
    )
    docs = data.get("response", {}).get("docs", [])
    out = []
    for doc in docs[:per_query]:
        ident = doc.get("identifier")
        if not ident:
            continue
        meta = _get_json(f"https://archive.org/metadata/{ident}")
        mp4s = [f for f in meta.get("files", []) if f.get("name", "").lower().endswith(".mp4")]
        if mp4s:
            best = max(mp4s, key=lambda x: int(x.get("size") or 0))
            out.append({"url": f"https://archive.org/download/{ident}/{urllib.parse.quote(best['name'])}",
                        "kind": "video", "ext": ".mp4", "width": 0, "height": 0})
    return out


def search_pexels(query: str, per_query: int, kind: str, api_key: str) -> list[dict]:
    if not api_key:
        return []
    if kind == "video":
        url = f"https://api.pexels.com/videos/search?query={urllib.parse.quote(query)}&per_page={min(per_query, 40)}"
    else:
        url = f"https://api.pexels.com/v1/search?query={urllib.parse.quote(query)}&per_page={min(per_query, 80)}&orientation=landscape"
    data = _get_json(url, headers={"Authorization": api_key})
    out = []
    if kind == "video":
        for v in data.get("videos", []):
            files = [f for f in (v.get("video_files") or [])
                     if f.get("file_type") == "video/mp4" and 1280 <= (f.get("width") or 0) <= 1920]
            if not files:
                files = [f for f in (v.get("video_files") or []) if f.get("file_type") == "video/mp4"]
            if files:
                best = min(files, key=lambda f: f.get("width") or 0)
                out.append({"url": best["link"], "kind": "video", "ext": ".mp4",
                            "width": best.get("width") or 0, "height": best.get("height") or 0})
    else:
        for p in data.get("photos", []):
            src = p.get("src", {})
            u = src.get("original") or src.get("large2x") or ""
            if u:
                out.append({"url": u, "kind": "image", "ext": ".jpeg",
                            "width": p.get("width") or 0, "height": p.get("height") or 0})
    return out


def search_pixabay(query: str, per_query: int, kind: str, api_key: str) -> list[dict]:
    if not api_key:
        return []
    if kind == "video":
        endpoint, extra = "https://pixabay.com/api/videos/", {"video_type": "film"}
    else:
        endpoint, extra = "https://pixabay.com/api/", {"image_type": "photo"}
    params = urllib.parse.urlencode({**extra, "key": api_key, "q": query,
                                     "per_page": min(per_query, 50), "safesearch": "true"})
    data = _get_json(f"{endpoint}?{params}")
    out = []
    for hit in data.get("hits", []):
        if kind == "video":
            best = (hit.get("videos") or {}).get("large") or (hit.get("videos") or {}).get("medium")
            if best:
                out.append({"url": best["url"], "kind": "video", "ext": ".mp4",
                            "width": best.get("width") or 0, "height": best.get("height") or 0})
        else:
            u = hit.get("largeImageURL") or ""
            if u:
                out.append({"url": u, "kind": "image", "ext": ".jpg",
                            "width": hit.get("imageWidth") or 0, "height": hit.get("imageHeight") or 0})
    return out


def collect_for_scenes(storyboard: dict, media_dir: Path, per_scene: int = 6,
                       video_ratio: float = 0.15, progress=None) -> list[Path]:
    """جمع وسائط لكل مشهد حسب كلماته المفتاحية وإرجاع قائمة الملفات."""
    pexels_key = os.environ.get("PEXELS_API_KEY", "").strip()
    pixabay_key = os.environ.get("PIXABAY_API_KEY", "").strip()
    media_dir.mkdir(parents=True, exist_ok=True)

    seen_hashes: set[str] = set()
    saved: list[Path] = []
    scenes = storyboard.get("scenes", [])
    done = 0

    def report(msg: str):
        if progress:
            progress(msg)

    for scene in scenes:
        want_videos = max(1, round(per_scene * video_ratio))
        want_images = max(1, per_scene - want_videos)
        items: list[dict] = []

        for kw in scene.get("keywords", [])[:3]:
            items += search_wikimedia_images(kw, want_images + 2)
            items += search_openverse_images(kw, want_images + 2)
            items += search_pexels(kw, want_images + 2, "image", pexels_key)
            items += search_pixabay(kw, want_images + 2, "image", pixabay_key)
        items += search_archive_videos(scene["keywords"][0], want_videos)
        items += search_pexels(scene["keywords"][0], want_videos, "video", pexels_key)
        items += search_pixabay(scene["keywords"][0], want_videos, "video", pixabay_key)

        got_img = got_vid = 0
        slug = re.sub(r"[^a-zA-Z0-9\u0600-\u06FF]+", "_", scene["keywords"][0])[:20] or f"scene{scene['scene_id']}"
        for it in items:
            if got_img >= want_images and got_vid >= want_videos:
                break
            if it["kind"] == "image" and got_img >= want_images:
                continue
            if it["kind"] == "video" and got_vid >= want_videos:
                continue
            idx = len(saved) + 1
            prefix = "img" if it["kind"] == "image" else "vid"
            dest = media_dir / f"s{scene['scene_id']:02d}_{prefix}_{idx:04d}_{slug}{it['ext']}"
            try:
                req = urllib.request.Request(it["url"], headers=USER_AGENT)
                with urllib.request.urlopen(req, timeout=60) as resp:
                    data = resp.read(MAX_FILE_BYTES + 1)
            except Exception:
                continue
            if len(data) > MAX_FILE_BYTES:
                continue
            if it["kind"] == "image" and len(data) < MIN_IMAGE_BYTES:
                continue
            if it["kind"] == "video" and len(data) < MIN_VIDEO_BYTES:
                continue
            digest = hashlib.sha256(data).hexdigest()
            if digest in seen_hashes:
                continue
            seen_hashes.add(digest)
            dest.write_bytes(data)
            saved.append(dest)
            if it["kind"] == "image":
                got_img += 1
            else:
                got_vid += 1
        done += 1
        report(f"مشهد {done}/{len(scenes)}: صور={got_img} فيديو={got_vid}")

    return saved
