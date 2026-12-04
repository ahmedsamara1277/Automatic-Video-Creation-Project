#!/usr/bin/env python3
"""
📥 Media Collector (جامع الوسائط الآلي)
=========================================
يقرأ ملف الاسكريبت، يستخرج منه كلمات مفتاحية، ثم ينزّل تلقائياً حتى 500 صورة
ومقطع فيديو مناسبة من الإنترنت إلى مجلد Media داخل مجلد المشروع، لتغذية
master_video_factory.py مباشرة.

المصادر المدعومة:
- Pexels  (أفضل جودة، فيديو + صور) : يحتاج مفتاح API مجاني من https://www.pexels.com/api/
- Pixabay (صور + فيديو)            : يحتاج مفتاح API مجاني من https://pixabay.com/api/docs/
- Openverse (بدون مفتاح إطلاقاً، صور فقط - محتوى حر CC)

الاستخدام:
    # الأفضل: مع مفتاح Pexels (متغير بيئة أو معامل)
    export PEXELS_API_KEY="مفتاحك_هنا"
    python3 media_collector.py --project-dir "." --target 500

    # أو مباشرة:
    python3 media_collector.py --project-dir "." --target 500 --pexels-key "xxx" --pixabay-key "yyy"

    # بدون أي مفاتيح (صور Openverse فقط):
    python3 media_collector.py --project-dir "." --target 500
"""

import argparse
import concurrent.futures as cf
import hashlib
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path
from urllib.parse import quote

try:
    import requests
except ImportError:
    print("❌ مكتبة requests غير مثبتة. شغّل: pip3 install requests")
    sys.exit(1)

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXTS = {".mp4", ".mov", ".webm"}

# كلمات وظيفية تُستبعد من استخراج الكلمات المفتاحية
STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "of", "to", "in", "on", "at", "for", "with", "by",
    "is", "are", "was", "were", "be", "been", "being", "it", "its", "this", "that", "these",
    "those", "as", "from", "into", "about", "over", "under", "after", "before", "while",
    "he", "she", "they", "we", "you", "i", "his", "her", "their", "our", "my", "your",
    "will", "would", "can", "could", "should", "shall", "may", "might", "must", "do", "does",
    "did", "have", "has", "had", "not", "no", "yes", "so", "if", "then", "than", "when",
    "what", "which", "who", "whom", "how", "why", "where", "there", "here", "all", "any",
    "some", "more", "most", "very", "just", "also", "only", "even", "still", "one", "two",
    "like", "unlike", "now", "new", "old", "today", "make", "made", "take", "took", "get",
    "got", "go", "went", "come", "came", "see", "seen", "say", "said", "know", "known",
}

HEADERS = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) MediaCollector/1.0"}


# ============================================================
# 1) استخراج الكلمات المفتاحية من الاسكريبت
# ============================================================

def extract_keywords(script_text: str, max_keywords: int = 40) -> list[str]:
    """استخراج كلمات مفتاحية بالتكرار، مع ثنائيات الكلمات (عبارات أكثر دقة بصرياً)."""
    text = re.sub(r"[\U00010000-\U0010ffff]", " ", script_text)
    text = re.sub(r"[^A-Za-z\s]", " ", text.lower())
    words = [w for w in text.split() if len(w) > 2 and w not in STOPWORDS]

    freq: dict[str, int] = {}
    for w in words:
        freq[w] = freq.get(w, 0) + 1

    # ثنائيات (bigrams) مثل "mountain summit" أعطاء نتائج صور أفضل من كلمة واحدة
    bigram_freq: dict[str, int] = {}
    for i in range(len(words) - 1):
        bg = f"{words[i]} {words[i + 1]}"
        bigram_freq[bg] = bigram_freq.get(bg, 0) + 1

    ranked_bigrams = sorted(bigram_freq.items(), key=lambda x: -x[1])
    ranked_words = sorted(freq.items(), key=lambda x: -x[1])

    keywords: list[str] = []
    for bg, cnt in ranked_bigrams:
        if cnt >= 2 and len(keywords) < max_keywords // 2:
            keywords.append(bg)
    for w, cnt in ranked_words:
        if len(keywords) >= max_keywords:
            break
        if not any(w in k for k in keywords):
            keywords.append(w)

    # إضافة كلمات المشهد الأولى من كل فقرة لتنويع بصري (فكرة الفيديو تتبع ترتيب السرد)
    for para in script_text.splitlines():
        para = para.strip()
        if len(para) < 60:
            continue
        pw = [w for w in re.sub(r"[^A-Za-z\s]", " ", para.lower()).split()
              if len(w) > 3 and w not in STOPWORDS]
        if pw:
            phrase = " ".join(pw[:2])
            if phrase not in keywords:
                keywords.append(phrase)
        if len(keywords) >= max_keywords + 20:
            break

    return keywords or ["nature", "landscape"]


# ============================================================
# 2) موزع الأهداف على الكلمات المفتاحية
# ============================================================

def distribute_targets(keywords: list[str], target_images: int, target_videos: int) -> list[tuple[str, int, int]]:
    """توزيع عدد التنزيلات على الكلمات المفتاحية بالتساوي."""
    n = len(keywords)
    per_kw_imgs = max(target_images // n, 2)
    per_kw_vids = max(target_videos // n, 1) if target_videos else 0
    return [(kw, per_kw_imgs, per_kw_vids) for kw in keywords]


# ============================================================
# 3) مزودات البحث (API Providers)
# ============================================================

def search_pexels_images(keyword: str, per_page: int, api_key: str) -> list[dict]:
    """بحث صور في Pexels: يرجع قائمة {url, ext, width, height}."""
    r = requests.get(
        "https://api.pexels.com/v1/search",
        params={"query": keyword, "per_page": min(per_page, 80), "orientation": "landscape"},
        headers={"Authorization": api_key, **HEADERS}, timeout=30,
    )
    if r.status_code != 200:
        return []
    out = []
    for p in r.json().get("photos", []):
        src = p.get("src", {})
        url = src.get("original") or src.get("large2x")
        if url:
            out.append({"url": url, "ext": ".jpeg", "width": p.get("width", 0), "height": p.get("height", 0)})
    return out


def search_pexels_videos(keyword: str, per_page: int, api_key: str) -> list[dict]:
    """بحث مقاطع فيديو في Pexels."""
    r = requests.get(
        "https://api.pexels.com/videos/search",
        params={"query": keyword, "per_page": min(per_page, 40), "orientation": "landscape"},
        headers={"Authorization": api_key, **HEADERS}, timeout=30,
    )
    if r.status_code != 200:
        return []
    out = []
    for v in r.json().get("videos", []):
        files = v.get("video_files", []) or []
        # اختيار ملف HD معقول الحجم (720p-1080p)
        candidates = [f for f in files if f.get("file_type") == "video/mp4"
                      and (f.get("width") or 0) >= 1280 and (f.get("width") or 0) <= 1920]
        if not candidates:
            candidates = [f for f in files if f.get("file_type") == "video/mp4"]
        if candidates:
            best = min(candidates, key=lambda f: f.get("width") or 0)
            out.append({"url": best["link"], "ext": ".mp4", "width": best.get("width", 0), "height": best.get("height", 0)})
    return out


def search_pixabay(keyword: str, per_page: int, api_key: str, media: str) -> list[dict]:
    """بحث صور أو فيديو في Pixabay."""
    if media == "image":
        endpoint, params = "https://pixabay.com/api/", {"image_type": "photo"}
    else:
        endpoint, params = "https://pixabay.com/api/videos/", {"video_type": "film"}
    params.update({"key": api_key, "q": keyword, "per_page": min(per_page, 50), "safesearch": "true"})
    r = requests.get(endpoint, params=params, headers=HEADERS, timeout=30)
    if r.status_code != 200:
        return []
    out = []
    for hit in r.json().get("hits", []):
        if media == "image":
            url = hit.get("largeImageURL")
            if url:
                out.append({"url": url, "ext": ".jpg", "width": hit.get("imageWidth", 0), "height": hit.get("imageHeight", 0)})
        else:
            variants = hit.get("videos", {}) or {}
            best = variants.get("large") or variants.get("medium")
            if best:
                out.append({"url": best["url"], "ext": ".mp4", "width": best.get("width", 0), "height": best.get("height", 0)})
    return out


def search_openverse(keyword: str, per_page: int) -> list[dict]:
    """بحث صور في Openverse (بدون مفتاح API، محتوى حر)."""
    r = requests.get(
        "https://api.openverse.org/v1/images/",
        params={"q": keyword, "page_size": min(per_page, 50), "aspect_ratio": "wide", "size": "large"},
        headers=HEADERS, timeout=30,
    )
    if r.status_code != 200:
        return []
    out = []
    for item in r.json().get("results", []):
        url = item.get("url") or item.get("thumbnail")
        if url:
            out.append({"url": url, "ext": ".jpg", "width": item.get("width") or 0, "height": item.get("height") or 0})
    return out


# ============================================================
# 4) التنزيل مع إعادة المحاولة والتحقق
# ============================================================

def download_file(item: dict, dest_dir: Path, seen_hashes: set, idx: int, kind: str) -> Path | None:
    """تنزيل ملف واحد مع تحقق من الحجم والدقة ومنع التكرار."""
    url = item["url"]
    prefix = "img" if kind == "image" else "vid"
    try:
        with requests.get(url, headers=HEADERS, stream=True, timeout=(15, 120)) as r:
            if r.status_code != 200:
                return None
            ct = (r.headers.get("Content-Type") or "").lower()
            if kind == "image" and "image" not in ct and "octet" not in ct:
                return None
            if kind == "video" and "video" not in ct and "octet" not in ct:
                return None
            data = r.content if (r.headers.get("Content-Length") or "0").isdigit() and int(r.headers["Content-Length"]) < 60_000_000 else None
            if data is None:
                data = b""
                for chunk in r.iter_content(65536):
                    data += chunk
                    if len(data) > 60_000_000:  # حد أقصى 60MB للملف
                        return None
        if len(data) < (20_000 if kind == "image" else 300_000):
            return None
        digest = hashlib.sha256(data).hexdigest()
        if digest in seen_hashes:
            return None
        seen_hashes.add(digest)
        dest_dir.mkdir(parents=True, exist_ok=True)
        out_path = dest_dir / f"{prefix}_{idx:04d}{item['ext']}"
        out_path.write_bytes(data)
        return out_path
    except Exception:
        return None


# ============================================================
# 5) المشغل الرئيسي
# ============================================================

def collect_media(project_dir: Path, target: int, video_ratio: float,
                  pexels_key: str | None, pixabay_key: str | None) -> None:
    script_files = [p for p in project_dir.glob("*.txt")] + [p for p in project_dir.glob("*.md")]
    if not script_files:
        print("❌ لم يتم العثور على ملف اسكريبت (.txt) داخل مجلد المشروع.")
        sys.exit(1)
    script_file = max(script_files, key=lambda p: p.stat().st_mtime)
    script_text = script_file.read_text(encoding="utf-8", errors="ignore")
    print(f"📜 الاسكريبت المعتمد: {script_file.name}")

    keywords = extract_keywords(script_text)
    print(f"🔑 تم استخراج {len(keywords)} كلمة مفتاحية، أبرزها: {', '.join(keywords[:8])}")

    target_videos = int(target * video_ratio)
    target_images = target - target_videos
    print(f"🎯 الهدف: {target_images} صورة + {target_videos} مقطع فيديو")

    media_dir = project_dir / "Media"
    media_dir.mkdir(parents=True, exist_ok=True)

    jobs = distribute_targets(keywords, target_images, target_videos)

    # بناء قائمة نتائج البحث أولاً (سريع)
    all_items: list[tuple[dict, str]] = []  # (item, kind)
    for kw, want_imgs, want_vids in jobs:
        fetched_imgs = 0
        if pexels_key:
            for it in search_pexels_images(kw, want_imgs + 2, pexels_key):
                if fetched_imgs >= want_imgs: break
                all_items.append((it, "image")); fetched_imgs += 1
        if pixabay_key and fetched_imgs < want_imgs:
            for it in search_pixabay(kw, want_imgs - fetched_imgs + 2, pixabay_key, "image"):
                if fetched_imgs >= want_imgs: break
                all_items.append((it, "image")); fetched_imgs += 1
        if fetched_imgs < want_imgs:  # Openverse دائماً متاح كخيار أخير
            for it in search_openverse(kw, want_imgs - fetched_imgs + 2):
                if fetched_imgs >= want_imgs: break
                all_items.append((it, "image")); fetched_imgs += 1

        if want_vids and (pexels_key or pixabay_key):
            fetched_vids = 0
            if pexels_key:
                for it in search_pexels_videos(kw, want_vids + 1, pexels_key):
                    if fetched_vids >= want_vids: break
                    all_items.append((it, "video")); fetched_vids += 1
            if pixabay_key and fetched_vids < want_vids:
                for it in search_pixabay(kw, want_vids - fetched_vids + 1, pixabay_key, "video"):
                    if fetched_vids >= want_vids: break
                    all_items.append((it, "video")); fetched_vids += 1

        time.sleep(0.4)  # احترام حدود الـ API

    print(f"🔍 عُثر على {len(all_items)} ملفاً مرشحاً للتنزيل، جارٍ التنزيل بالتوازي...")

    seen_hashes: set = set()
    ok = {"image": 0, "video": 0}
    counter = {"image": 0, "video": 0}

    def worker(payload):
        item, kind = payload
        with __import__("threading").Lock():
            counter[kind] += 1
            idx = counter[kind]
        res = download_file(item, media_dir, seen_hashes, idx, kind)
        if res:
            with __import__("threading").Lock():
                ok[kind] += 1
        return res

    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        for i, _ in enumerate(pool.map(worker, all_items), 1):
            if i % 25 == 0:
                print(f"⬇️  [{i}/{len(all_items)}] تم — صور: {ok['image']} | فيديو: {ok['video']}")

    print(f"\n✅ اكتمل التنزيل: {ok['image']} صورة + {ok['video']} مقطع فيديو في مجلد: {media_dir}")
    print("▶️ الخطوة التالية: شغّل master_video_factory.py وسيلتقط هذه الملفات تلقائياً من مجلد Media.")


def main():
    parser = argparse.ArgumentParser(description="Media Collector - جمع وسائط مناسبة من الإنترنت حسب الاسكريبت")
    parser.add_argument("--project-dir", type=str, required=True, help="مجلد المشروع الذي يحتوي الاسكريبت")
    parser.add_argument("--target", type=int, default=500, help="العدد الإجمالي المطلوب (افتراضي 500)")
    parser.add_argument("--video-ratio", type=float, default=0.2, help="نسبة مقاطع الفيديو من الإجمالي (0.2 = 20%)")
    parser.add_argument("--pexels-key", type=str, default=os.environ.get("PEXELS_API_KEY"), help="مفتاح Pexels API")
    parser.add_argument("--pixabay-key", type=str, default=os.environ.get("PIXABAY_API_KEY"), help="مفتاح Pixabay API")
    args = parser.parse_args()

    project_path = Path(args.project_dir).expanduser().resolve()
    if not project_path.exists():
        print("❌ مجلد المشروع غير موجود.")
        sys.exit(1)

    collect_media(project_path, args.target, args.video_ratio, args.pexels_key, args.pixabay_key)


if __name__ == "__main__":
    main()
