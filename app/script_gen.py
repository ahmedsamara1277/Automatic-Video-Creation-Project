#!/usr/bin/env python3
"""
📝 Script Generator (مولّد السكريبت والمخطط)
=============================================
تحويل المادة الموثقة إلى سرد قصصي مقسّم إلى مشاهد، مع كلمات مفتاحية
بصرية لكل مشهد تُستخدم في جمع الوسائط، وحفظ script.txt و storyboard.json.
"""

import json
import re
from pathlib import Path

SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")

EN_STOPWORDS = set("""
a an the and or but if while of for to from in on at by with without into over under
is are was were be been being am do does did doing have has had having i you he she it
we they them his her its their our your my me him us as that this these those there here
when where which who whom what why how all any both each few more most other some such
no nor not only own same so than too very can will just should now also about after
before between during through up down out off again further once because until would
could may might must shall this however its it's said says according
""".split())

AR_STOPWORDS = set("""
في من على إلى عن مع هذا هذه ذلك تلك التي الذي الذين كان كانت يكون قد لقد ثم كما بل
حتى إن أن أنه أنها هو هي هم هن ما لا لم لن كل بعض غير بين عند بعد قبل خلال حول تحت فوق
""".split())

STOPWORDS = EN_STOPWORDS | AR_STOPWORDS


def clean_narration(text: str) -> str:
    text = re.sub(r"=+\s*.*?\s*=+", " ", text)
    text = re.sub(r"\s*\([^)]{0,90}\)", "", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def top_keywords(text: str, limit: int = 6) -> list[str]:
    words = re.findall(r"[\w][\w'-]{3,}", text.lower())
    freq: dict[str, int] = {}
    for w in words:
        if w in STOPWORDS or w.isdigit():
            continue
        freq[w] = freq.get(w, 0) + 1
    ranked = sorted(freq.items(), key=lambda kv: kv[1], reverse=True)
    return [w for w, _ in ranked[:limit]]


def top_bigrams(text: str, limit: int = 3) -> list[str]:
    words = [w for w in re.findall(r"[\w][\w'-]{3,}", text.lower()) if w not in STOPWORDS]
    freq: dict[str, int] = {}
    for i in range(len(words) - 1):
        bg = f"{words[i]} {words[i + 1]}"
        freq[bg] = freq.get(bg, 0) + 1
    ranked = sorted(freq.items(), key=lambda kv: kv[1], reverse=True)
    return [bg for bg, cnt in ranked if cnt >= 2][:limit]


def scene_keywords(narration: str, topic: str) -> list[str]:
    """كلمات بحث بصرية للمشهد: الموضوع + عبارات ثنائية + كلمات متكررة."""
    keywords = [topic]
    for bg in top_bigrams(narration, 2):
        if bg.lower() != topic.lower():
            keywords.append(bg)
    for kw in top_keywords(narration, 4):
        if not any(kw in k.lower() for k in keywords):
            keywords.append(kw)
    return keywords[:6]


def build_storyboard(topic: str, research: dict | None, duration_min: int = 3,
                     instructions: str = "") -> dict:
    """بناء مخطط المشاهد من المادة الموثقة حسب المدة المطلوبة."""
    target_sec = max(60, duration_min * 60)
    scene_len_sec = 22
    n_scenes = max(3, min(30, round(target_sec / scene_len_sec)))

    extract = (research or {}).get("extract", "").strip()
    focus = (instructions or "").strip()
    body = clean_narration(f"{focus} {extract}".strip()) if focus else clean_narration(extract)
    if not body:
        body = f"{topic}."

    sentences = [s.strip() for s in SENT_SPLIT.split(body) if len(s.split()) >= 3]
    words_per_scene = max(28, round(target_sec * 2.6 / n_scenes))

    # تفكيك الجمل الطويلة جداً (نصوص بلا ترقيم نهائي) إلى نوافذ كلمات
    exploded: list[str] = []
    for s in sentences:
        words = s.split()
        if len(words) <= int(words_per_scene * 1.5):
            exploded.append(s)
            continue
        for i in range(0, len(words), words_per_scene):
            part = " ".join(words[i:i + words_per_scene])
            if len(part.split()) >= 3:
                exploded.append(part)
    sentences = exploded

    chunks: list[list[str]] = []
    cur: list[str] = []
    cur_words = 0
    for s in sentences:
        cur.append(s)
        cur_words += len(s.split())
        if cur_words >= words_per_scene:
            chunks.append(cur)
            cur, cur_words = [], 0
            if len(chunks) >= n_scenes:
                break
    if cur and len(chunks) < n_scenes:
        chunks.append(cur)
    if not chunks:
        chunks = [[f"{topic}."]]

    scenes = []
    for i, chunk in enumerate(chunks, 1):
        narration = " ".join(chunk)
        scenes.append({
            "scene_id": i,
            "narration": narration,
            "keywords": scene_keywords(narration, topic),
        })

    return {
        "project_name": re.sub(r"[^\w\- ]+", "", topic).strip().replace(" ", "_") or "video_project",
        "topic": topic,
        "research_url": (research or {}).get("url", ""),
        "sources": (research or {}).get("sources", []),
        "target_duration_sec": target_sec,
        "total_scenes": len(scenes),
        "scenes": scenes,
    }


def extract_entity_phrases(text: str, max_phrases: int = 8) -> list[str]:
    """أسماء وأعلام مذكورة في النص (كلمات تبدأ بحرف كبير) لتحسين بحث الوسائط."""
    pattern = re.compile(r"\b(?:[A-Z][a-zA-Z]+(?:[-'][a-zA-Z]+)?\s){1,2}[A-Z][a-zA-Z]+\b")
    phrases = []
    for m in pattern.finditer(text):
        phrase = m.group(0).strip()
        if len(phrase.split()) >= 2 and phrase.lower() not in [p.lower() for p in phrases]:
            phrases.append(phrase)
        if len(phrases) >= max_phrases:
            break
    return phrases


def build_news_storyboard(topic: str, brief: str, articles: list[dict],
                          duration_min: int = 2) -> dict:
    """مخطط خبري سريع: خطّاف → ماذا حدث → التفاصيل → السياق → الخاتمة."""
    body = clean_narration(brief)
    sentences = [s.strip() for s in SENT_SPLIT.split(body) if len(s.split()) >= 3]
    words_per_scene = max(30, round(duration_min * 60 * 2.7 / 5))

    hook = f"Breaking developments in {topic}. {sentences[0] if sentences else ''}".strip()
    rest = sentences[1:]

    chunks: list[list[str]] = [[hook]]
    cur: list[str] = []
    cur_words = 0
    for s in rest:
        cur.append(s)
        cur_words += len(s.split())
        if cur_words >= words_per_scene and len(chunks) < 4:
            chunks.append(cur)
            cur, cur_words = [], 0
    if cur:
        chunks.append(cur)
    chunks.append([f"Stay tuned as the story of {topic} continues to develop."])

    entities = extract_entity_phrases(" ".join(articles[0]["snippet"] for a in articles[:1]) if articles else body)
    scenes = []
    for i, chunk in enumerate(chunks, 1):
        narration = " ".join(chunk)
        keywords = [topic] + entities[:3] + [kw for kw in top_keywords(narration, 3)
                                              if not any(kw in k.lower() for k in [topic] + entities[:3])]
        scenes.append({"scene_id": i, "narration": narration, "keywords": keywords[:6]})

    return {
        "project_name": re.sub(r"[^\w\- ]+", "", topic).strip().replace(" ", "_") or "news_video",
        "topic": topic,
        "mode": "news",
        "research_url": "",
        "sources": [a["link"] for a in articles[:6]],
        "target_duration_sec": duration_min * 60,
        "total_scenes": len(scenes),
        "scenes": scenes,
    }


def build_reference_storyboard(topic: str, reference_text: str, instructions: str = "",
                               duration_min: int = 3) -> dict:
    """مخطط من مادة فيديو مرجعي: أول جملة عنوان جاذب ثم إعادة سرد احترافية."""
    body = clean_narration(f"{instructions} {reference_text}".strip() if instructions else reference_text)
    if not body:
        body = f"{topic}."
    doc = {"extract": body, "url": "", "sources": []}
    storyboard = build_storyboard(topic, doc, duration_min, "")
    storyboard["mode"] = "reference"
    if storyboard["scenes"]:
        first = storyboard["scenes"][0]["narration"]
        storyboard["scenes"][0]["narration"] = f"{first}"
    return storyboard


def save_project_files(storyboard: dict, project_dir: Path) -> tuple[Path, Path]:
    """حفظ السكريبت النصي (قابل للتعديل يدوياً) والمخطط JSON."""
    project_dir.mkdir(parents=True, exist_ok=True)
    script_path = project_dir / "final script.txt"
    script_path.write_text(
        "\n\n".join(s["narration"] for s in storyboard["scenes"]) + "\n",
        encoding="utf-8",
    )
    storyboard_path = project_dir / "storyboard.json"
    storyboard_path.write_text(
        json.dumps(storyboard, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return script_path, storyboard_path
