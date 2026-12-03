#!/usr/bin/env python3
"""
🏭 Pipeline (منسّق الإنتاج الكامل)
===================================
الدالة create_video تنفّذ الدورة كاملة من الموضوع إلى الفيديو النهائي:
بحث موثق → سكريبت ومخطط → جمع وسائط → تعليق صوتي وترجمة → مونتاج وتصدير.
مع دعم وضع "جمع الوسائط فقط" وإعادة استخدام سكريبت موجود (بعد تعديله يدوياً).
"""

import json
import re
import shutil
import time
from pathlib import Path

from . import OperationCancelled, media, news, reference, render, research, script_gen, voice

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
                 fps: int = 30, media_only: bool = False, mode: str = "documentary",
                 music_path: Path | None = None, progress=None,
                 script_text: str | None = None, audio_path: Path | None = None,
                 media_dir_src: Path | None = None,
                 cancel_event=None, resume_dir: Path | None = None) -> Path:
    """تنفيذ خط الإنتاج كاملاً وإرجاع مسار ملف الفيديو النهائي.

mode: "documentary" (شخصيات ومواضيع تاريخية) | "news" (خبر عاجل سريع)
      | "reference" (إعادة إنتاج احترافية لموضوع فيديو مرجعي — أول رابط في source_urls).
كل المصادر مجانية بالكامل: ويكيبيديا، Google News RSS، ويكيميديا، Openverse،
أرشيف الإنترنت، edge-tts، و yt-dlp (اختياري للوضع المرجعي).

وضع "التركيب من ملفاتي" — تمرير أيٍّ من:
- script_text: سكريبت جاهز (يتخطى البحث وتوليد السكريبت).
- audio_path: ملف صوتي جاهز (يتخطى توليد الصوت؛ الترجمة تُستخرج من الصوت تلقائياً).
- media_dir_src: مجلد صور/مقاطع تملكها (يتخطى التنزيل ويستخدمها بدلاً منه).
"""
    report = progress or (lambda msg: None)
    out_w, out_h = RATIOS.get(ratio, RATIOS["16:9"])
    articles: list[dict] = []
    storyboard: dict | None = None

    project_dir = (output_root or Path.cwd()) / f"{_slug(topic)}_{time.strftime('%Y%m%d_%H%M%S')}"
    if resume_dir is not None and resume_dir.exists():
        project_dir = resume_dir
    create_video.last_project = project_dir

    def _check_cancel():
        if cancel_event is not None and cancel_event.is_set():
            raise OperationCancelled("cancelled")

    project_dir.mkdir(parents=True, exist_ok=True)
    report(f"📁 مجلد المشروع: {project_dir}")

    # 0) وضع التركيب من ملفات المستخدم: سكريبت جاهز يتخطى البحث والنمط بالكامل
    script_path = project_dir / "final script.txt"
    custom_script = script_text is not None and bool(script_text.strip())
    if custom_script:
        script_path.write_text(script_text.strip() + "\n", encoding="utf-8")
        mode = "documentary"
        report("📝 سيتم استخدام السكريبت المرفق كما هو (بدون بحث أو توليد).")

    _check_cancel()
    # 1) المادة المصدرية حسب النمط (وثائقي / خبر / مرجعي) — كل المصادر مجانية
    if mode == "news":
        report("📰 جاري جمع أحدث الأخبار عن الموضوع (Google News RSS)...")
        articles = news.fetch_news(topic)
        if articles:
            report(f"✅ عُثر على {len(articles)} خبراً حديثاً")
            brief = news.build_news_brief(topic, articles)
            storyboard = script_gen.build_news_storyboard(topic, brief, articles, duration_min)
        else:
            report("⚠️ لا توجد نتائج إخبارية — التحويل إلى البحث الموثق المعتاد.")
            mode = "documentary"

    if mode == "reference":
        ref_url = (source_urls or [""])[0]
        report("🎥 جاري استخراج مادة الفيديو المرجعي (yt-dlp مجاني)...")
        ref_text = reference.extract_reference(ref_url, project_dir)
        if ref_text.strip():
            report("✅ تم استخراج نص الفيديو المرجعي وترجمته")
            storyboard = script_gen.build_reference_storyboard(topic, ref_text, instructions, duration_min)
        else:
            report("⚠️ تعذر الاستخراج (ثبّت yt-dlp أو استخدم توجيهات نصية) — التحويل إلى البحث الموثق.")
            mode = "documentary"

    doc = None
    if mode == "documentary" and not custom_script:
        report("📚 جاري جمع المعلومات الموثقة عن الموضوع...")
        doc = research.research_topic(topic, source_urls)
        if doc:
            report(f"✅ المصدر الموثق: {doc.get('title', topic)}")

    _check_cancel()
    # 2) السكريبت والمخطط (إعادة استخدام إن وُجد سكريبت معدّل يدوياً أو مرفق من المستخدم)
    sb_path = project_dir / "storyboard.json"
    if sb_path.exists():
        try:
            loaded = json.loads(sb_path.read_text(encoding="utf-8"))
            if loaded and loaded.get("scenes"):
                storyboard = loaded
                report("\u267b\ufe0f \u0627\u0633\u062a\u0626\u0646\u0627\u0641: \u0627\u0633\u062a\u062e\u062f\u0627\u0645 \u0627\u0644\u0645\u062e\u0637\u0637 \u0627\u0644\u0645\u062d\u0641\u0648\u0638 (storyboard.json).")
        except Exception:
            pass
    has_existing_script = script_path.exists() and script_path.stat().st_size > 100
    if has_existing_script:
        report("📝 تم العثور على سكريبت موجود — سيتم استخدامه كما هو (عدّله إن أردت ثم أعد التشغيل).")
        storyboard = script_gen.build_storyboard(topic, doc, duration_min, instructions)
    elif storyboard is None:
        report("📝 جاري بناء السكريبت والمخطط الزمني...")
        storyboard = script_gen.build_storyboard(topic, doc, duration_min, instructions)
    if not has_existing_script:
        script_gen.save_project_files(storyboard, project_dir)
        report(f"✅ السكريبت جاهز: {len(storyboard['scenes'])} مشاهد (~{storyboard['target_duration_sec'] // 60} دقيقة)")

    _check_cancel()
    # 3) جمع الوسائط (من مجلد المستخدم إن وُجد — وإلا التنزيل من المصادر المجانية)
    media_dir = project_dir / "Media"
    if media_dir_src is not None:
        media_dir.mkdir(parents=True, exist_ok=True)
        report(f"🖼️ جارٍ استخدام ملفاتك من: {media_dir_src}")
        files = []
        for p in sorted(media_dir_src.rglob("*")):
            if p.is_file() and p.suffix.lower() in (render.IMAGE_EXTS | render.VIDEO_EXTS) \
                    and p.stat().st_size <= 60_000_000:
                dest = media_dir / p.name
                if not dest.exists():
                    shutil.copy2(p, dest)
                files.append(dest)
        if not files:
            raise RuntimeError("مجلد الوسائط المرفق لا يحتوي صوراً أو مقاطع فيديو صالحة (jpg/png/mp4/mov/webm).")
        report(f"✅ تم نسخ {len(files)} ملفاً من ملفاتك إلى مجلد Media")
    else:
        pre = [q for q in media_dir.rglob("*") if q.is_file() and q.suffix.lower()
               in (render.IMAGE_EXTS | render.VIDEO_EXTS)] if media_dir.exists() else []
        if storyboard is not None and len(pre) >= max(6, 3 * len(storyboard["scenes"])):
            files = list(pre)
            report(f"♻️ استئناف: استخدام {len(files)} ملفاً بصرياً مُجمَّعاً سابقاً.")
        else:
            report("🖼️ جارٍ جمع الصور والمقاطع المناسبة من المصادر المجانية...")
            files = media.collect_for_scenes(storyboard, media_dir, per_scene=6,
                                             video_ratio=0.15,
                                             progress=lambda m: report(f"   🖼️ {m}"))
            if mode == "news" and articles:
                news_imgs = news.collect_article_images(articles, media_dir)
                files = news_imgs + files
                report(f"   📰 أُضيفت {len(news_imgs)} صورة من المقالات الإخبارية (راجع Media/ATTRIBUTION.txt)")
            report(f"✅ تم تنزيل {len(files)} أصلاً بصرياً في مجلد Media")
    if media_only:
        return project_dir

    _check_cancel()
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

    _check_cancel()
    # 5) التعليق الصوتي والترجمة (ملف صوتي مرفق يتخطى التوليد)
    narration = script_path.read_text(encoding="utf-8", errors="ignore") if script_path.exists() \
        else "\n\n".join(s["narration"] for s in storyboard["scenes"])
    target_sec = max(30.0, duration_min * 60.0)
    tmp_dir = project_dir / "_tmp"
    srt_path: Path | None
    if audio_path is not None:
        report(f"🎙️ استخدام الملف الصوتي المرفق: {audio_path.name}")
        if not audio_path.is_file():
            raise RuntimeError("الملف الصوتي المرفق غير موجود.")
        tmp_dir.mkdir(parents=True, exist_ok=True)
        voice_wav = tmp_dir / "voice.wav"
        voice._run_ffmpeg(ffmpeg, ["-i", str(audio_path), "-ar", "44100", "-ac", "2", str(voice_wav)])
        total_sec = voice._probe_duration(ffprobe, voice_wav)
        report(f"✅ مدة التعليق الصوتي: {total_sec:.0f} ثانية")
        srt_path = None
        try:
            from .edits import auto_generate_srt
            report("💬 جارٍ توليد الترجمة من الصوت المرفق (نموذج base الأسرع)...")
            srt_path = auto_generate_srt(audio_path, tmp_dir / "voice.srt", ffmpeg,
                                         model_size="base", cancel_event=cancel_event,
                                         progress=lambda m: report(f"   💬 {m}"))
        except Exception as e:
            if isinstance(e, OperationCancelled):
                raise
            report(f"⚠️ تعذّر توليد الترجمة ({e}) — سيكتمل الفيديو بدون ترجمة.")
    elif (tmp_dir / "voice.wav").exists() and (tmp_dir / "voice.srt").exists():
        voice_wav = tmp_dir / "voice.wav"
        srt_path = tmp_dir / "voice.srt"
        total_sec = voice._probe_duration(ffprobe, voice_wav)
        report(f"♻️ استئناف: استخدام التعليق الصوتي المُولَّد سابقاً ({total_sec:.0f} ثانية).")
    else:
        report("🎙️ جارٍ توليد التعليق الصوتي والترجمة...")
        voice_wav, srt_path, total_sec, _ = voice.generate_voiceover(
            narration, tmp_dir, voice_name, ffmpeg, ffprobe,
            progress=lambda m: report(f"   🎙️ {m}"),
        )
        report(f"✅ مدة التعليق الصوتي: {total_sec:.0f} ثانية")

    _check_cancel()
    # 6) المونتاج والتصدير
    report("🎬 جاري المونتاج (حركة + دمج + صوت)...")
    base = tmp_dir / "base_video.mp4"
    render.assemble_base_video(accepted, tmp_dir, base, total_sec, fps, out_w, out_h,
                               ffmpeg, ffprobe, progress=lambda m: report(f"   🎬 {m}"))
    out_mp4 = project_dir / "final_render" / f"{_slug(topic)}.mp4"
    render.finalize_render(base, voice_wav, out_mp4, music_path, ffmpeg)
    if srt_path is not None:
        srt_path.replace(out_mp4.with_suffix(".srt"))
    report(f"🎉 اكتمل الفيديو: {out_mp4}")

    return out_mp4
