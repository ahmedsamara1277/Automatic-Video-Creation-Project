#!/usr/bin/env python3
"""
🏭 Pipeline (منسّق الإنتاج الكامل)
===================================
الدالة create_video تنفّذ الدورة كاملة من الموضوع إلى الفيديو النهائي:
بحث موثق → سكريبت ومخطط → جمع وسائط → تعليق صوتي وترجمة → مونتاج وتصدير.
مع دعم وضع "جمع الوسائط فقط" وإعادة استخدام سكريبت موجود (بعد تعديله يدوياً).
"""

import re
import time
from pathlib import Path

from . import media, render, research, script_gen, voice

RATIOS = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080),
}


def _slug(topic: str) -> str:
    slug = re.sub(r"[^\w\u0600-\u06FF\- ]+", "", topic).strip().replace(" ", "_")
    return slug[:50] or "video_project"


def create_video(topic: str, source_urls: list[str] | None = None,
                 instructions: str = "", duration_min: int = 3, ratio: str = "16:9",
                 output_root: Path | None = None, voice_name: str = "en-US-ChristopherNeural",
                 fps: int = 30, media_only: bool = False,
                 music_path: Path | None = None, progress=None) -> Path:
    """تنفيذ خط الإنتاج كاملاً وإرجاع مسار ملف الفيديو النهائي (المشروع عبر create_video.last_project)."""
    report = progress or (lambda msg: None)
    out_w, out_h = RATIOS.get(ratio, RATIOS["16:9"])

    project_dir = (output_root or Path.cwd()) / f"{_slug(topic)}_{time.strftime('%Y%m%d_%H%M%S')}"
    project_dir.mkdir(parents=True, exist_ok=True)
    report(f"📁 مجلد المشروع: {project_dir}")

    # 1) المعلومات الموثقة
    report("📚 جاري جمع المعلومات الموثقة عن الموضوع...")
    doc = research.research_topic(topic, source_urls)
    if doc:
        report(f"✅ المصدر الموثق: {doc.get('title', topic)}")

    # 2) السكريبت والمخطط (إعادة استخدام إن وُجد سكريبت معدّل يدوياً)
    script_path = project_dir / "final script.txt"
    if script_path.exists() and script_path.stat().st_size > 100:
        report("📝 تم العثور على سكريبت موجود — سيتم استخدامه كما هو (عدّله إن أردت ثم أعد التشغيل).")
        storyboard = script_gen.build_storyboard(topic, doc, duration_min, instructions)
    else:
        report("📝 جاري بناء السكريبت والمخطط الزمني...")
        storyboard = script_gen.build_storyboard(topic, doc, duration_min, instructions)
        script_gen.save_project_files(storyboard, project_dir)
        report(f"✅ السكريبت جاهز: {len(storyboard['scenes'])} مشاهد (~{storyboard['target_duration_sec'] // 60} دقيقة)")

    # 3) جمع الوسائط
    report("🖼️ جاري جمع الصور والمقاطع المناسبة من المصادر المجانية...")
    media_dir = project_dir / "Media"
    files = media.collect_for_scenes(storyboard, media_dir, per_scene=6,
                                     video_ratio=0.15,
                                     progress=lambda m: report(f"   🖼️ {m}"))
    report(f"✅ تم تنزيل {len(files)} أصلاً بصرياً في مجلد Media")
    if media_only:
        return project_dir

    # 4) الفرز والتحقق من الأصول
    ffmpeg = render.resolve_binary("ffmpeg", project_dir)
    ffprobe = render.resolve_binary("ffprobe", project_dir)
    report("🔍 فحص الأصول البصرية واستبعاد الضعيف والمكرر...")
    all_files = [p for p in media_dir.rglob("*") if p.is_file() and p.suffix.lower()
                 in render.IMAGE_EXTS | render.VIDEO_EXTS]
    seen_hashes: set[str] = set()
    accepted: list[tuple[Path, dict]] = []
    import hashlib
    for p in all_files:
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        if digest in seen_hashes:
            continue
        seen_hashes.add(digest)
        info = render.probe_media(ffprobe, p)
        if info is None:
            continue
        if p.suffix.lower() in render.IMAGE_EXTS and (info["width"] < 320 or info["height"] < 200):
            continue
        if p.suffix.lower() in render.VIDEO_EXTS and (info["duration_sec"] is None or info["duration_sec"] < 1.2):
            continue
        accepted.append((p, info))
    if not accepted:
        raise RuntimeError("لا توجد أصول بصرية صالحة للإنتاج. تحقق من الاتصال أو أضف ملفات يدوياً إلى مجلد Media.")
    report(f"✅ اعتُمد {len(accepted)} أصلاً بصرياً")

    # 5) التعليق الصوتي والترجمة
    narration = script_path.read_text(encoding="utf-8", errors="ignore") if script_path.exists() \
        else "\n\n".join(s["narration"] for s in storyboard["scenes"])
    target_sec = max(30.0, duration_min * 60.0)
    report("🎙️ جاري توليد التعليق الصوتي والترجمة...")
    tmp_dir = project_dir / "_tmp"
    voice_wav, srt_path, total_sec, _ = voice.generate_voiceover(
        narration, tmp_dir, voice_name, ffmpeg, ffprobe,
        progress=lambda m: report(f"   🎙️ {m}"),
    )
    report(f"✅ مدة التعليق الصوتي: {total_sec:.0f} ثانية")

    # 6) المونتاج والتصدير
    report("🎬 جاري المونتاج (حركة + دمج + صوت)...")
    base = tmp_dir / "base_video.mp4"
    render.assemble_base_video(accepted, tmp_dir, base, total_sec, fps, out_w, out_h,
                               ffmpeg, ffprobe, progress=lambda m: report(f"   🎬 {m}"))
    out_mp4 = project_dir / "final_render" / f"{_slug(topic)}.mp4"
    render.finalize_render(base, voice_wav, out_mp4, music_path, ffmpeg)
    srt_path.replace(out_mp4.with_suffix(".srt"))
    report(f"🎉 اكتمل الفيديو: {out_mp4}")

    create_video.last_project = project_dir
    return out_mp4
