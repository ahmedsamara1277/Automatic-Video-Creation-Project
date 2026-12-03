#!/usr/bin/env python3
"""
✂️ Edits (تعديل فيديو جاهز)
============================
تعديلات بسيطة على فيديو مكتمل عبر ffmpeg مباشرة، بدون إعادة إنتاج:
- قص مقطع (حذف فترة زمنية).
- استبدال مشهد: حذف فترة وإدخال مقاطع جديدة من مجلد/ملف بديل بنفس أبعاد الفيديو.
- إلحاق مقطع في النهاية.
- إضافة caption: حرق ملف ترجمة SRT على الفيديو (أو استخراج الترجمة المدمجة إن وُجدت).
الأوقات تُقبل بصيغ: "90" أو "1:30" أو "01:02:03".
"""

import re
import shutil
import subprocess
import tempfile
import wave
from pathlib import Path

from . import OperationCancelled
from .render import IMAGE_EXTS, VIDEO_EXTS, build_motion_filter, probe_media
from .voice import _srt_time


class EditError(RuntimeError):
    pass


def parse_time(value: str) -> float:
    """تحويل وقت مُدخل إلى ثوانٍ: '90' أو '1:30' أو '01:02:03'."""
    value = (value or "").strip()
    if not value:
        raise EditError("أدخل قيمة وقت صحيحة.")
    if re.fullmatch(r"\d+(\.\d+)?", value):
        return float(value)
    parts = value.split(":")
    if not all(re.fullmatch(r"\d+(\.\d+)?", p) for p in parts) or len(parts) > 3:
        raise EditError(f"صيغة وقت غير مفهومة: {value} (استخدم 90 أو 1:30 أو 01:02:03)")
    seconds = 0.0
    for part in parts:
        seconds = seconds * 60 + float(part)
    return seconds


def run_ffmpeg(ffmpeg: str, args: list[str], cwd: Path | None = None) -> None:
    proc = subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *args],
                          capture_output=True, text=True, cwd=str(cwd) if cwd else None)
    if proc.returncode != 0:
        raise EditError(f"فشل ffmpeg:\n{proc.stderr[-1200:]}")


def video_info(ffprobe: str, video: Path) -> dict:
    info = probe_media(ffprobe, video)
    if not info or not info.get("width"):
        raise EditError(f"تعذر قراءة الفيديو: {video}")
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=r_frame_rate", "-of",
             "default=noprint_wrappers=1:nokey=1", str(video)],
            capture_output=True, text=True, timeout=60)
        num, den = (proc.stdout.strip().split("/") + ["1"])[:2]
        info["fps"] = round(int(num) / max(int(den), 1), 3) if int(den) else 30.0
    except Exception:
        info["fps"] = 30.0
    return info


def _encode_args(w: int, h: int, fps: float) -> list[str]:
    return ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
            "-r", f"{fps}", "-vf", f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
            f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps},format=yuv420p",
            "-c:a", "aac", "-b:a", "192k"]


def cut_segment(video: Path, start: float, end: float, out_path: Path,
                ffmpeg: str, w: int, h: int, fps: float) -> Path:
    """قص فترة [start, end) بإعادة ترميز دقيقة (متوافق مع أي نقطة في الفيديو)."""
    if end <= start:
        raise EditError("نهاية المقطع يجب أن تكون بعد بدايته.")
    run_ffmpeg(ffmpeg, ["-ss", f"{start:.3f}", "-to", f"{end:.3f}", "-i", str(video),
                        *_encode_args(w, h, fps), str(out_path)])
    return out_path


def concat_clips(clips: list[Path], out_path: Path, ffmpeg: str, tmp_dir: Path) -> Path:
    """دمج مقاطع مع توحيد الترميز عبر إعادة ترميز واحدة."""
    if not clips:
        raise EditError("لا توجد مقاطع للدمج.")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    concat_txt = tmp_dir / "edits_concat.txt"
    concat_txt.write_text("".join(f"file '{c.resolve()}'\n" for c in clips), encoding="utf-8")
    run_ffmpeg(ffmpeg, ["-f", "concat", "-safe", "0", "-i", str(concat_txt),
                        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                        "-c:a", "aac", "-b:a", "192k", str(out_path)])
    return out_path


def build_replacement_clip(source: Path, duration: float, w: int, h: int, fps: float,
                           tmp_dir: Path, ffmpeg: str, ffprobe: str) -> Path:
    """تحويل ملف/صور بديلة إلى مقطع موحّد بأبعاد الفيديو الأصلي."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    out_clip = tmp_dir / "replacement.mp4"

    if source.is_file():
        info = probe_media(ffprobe, source) or {}
        dur = min(duration, float(info.get("duration_sec") or duration))
        start = round(min(max(0.0, dur * 0.1), max(0.0, dur - dur)), 2)
        run_ffmpeg(ffmpeg, ["-ss", f"{start:.2f}", "-t", f"{duration:.2f}", "-i", str(source),
                            *_encode_args(w, h, fps), str(out_clip)])
        return out_clip

    if source.is_dir():
        files = sorted([p for p in source.rglob("*") if p.is_file()
                        and p.suffix.lower() in IMAGE_EXTS | VIDEO_EXTS])
        if not files:
            raise EditError(f"مجلد الاستبدال لا يحتوي صوراً أو مقاطع: {source}")
        per_item = duration / len(files)
        seg_clips = []
        for i, f in enumerate(files):
            seg = tmp_dir / f"repl_seg_{i:03d}.mp4"
            if f.suffix.lower() in IMAGE_EXTS:
                info = probe_media(ffprobe, f) or {"width": w, "height": h}
                vf = build_motion_filter("zoom_in", per_item, info["width"], info["height"], int(fps), w, h)
                if "[" in vf:
                    run_ffmpeg(ffmpeg, ["-loop", "1", "-i", str(f), "-t", f"{per_item:.2f}",
                                        "-filter_complex", vf, "-c:v", "libx264", "-preset", "veryfast",
                                        "-crf", "20", str(seg)])
                else:
                    run_ffmpeg(ffmpeg, ["-loop", "1", "-i", str(f), "-t", f"{per_item:.2f}",
                                        "-vf", vf, "-c:v", "libx264", "-preset", "veryfast",
                                        "-crf", "20", str(seg)])
            else:
                info = probe_media(ffprobe, f) or {}
                dur = min(per_item, float(info.get("duration_sec") or per_item))
                run_ffmpeg(ffmpeg, ["-t", f"{dur:.2f}", "-i", str(f),
                                    *_encode_args(w, h, fps), "-an", str(seg)])
            seg_clips.append(seg)
        if len(seg_clips) == 1:
            shutil.copy(seg_clips[0], out_clip)
        else:
            concat_clips(seg_clips, out_clip, ffmpeg, tmp_dir)
        return out_clip

    raise EditError(f"مسار الاستبدال غير موجود: {source}")


def replace_scene(video: Path, start: float, end: float, replacement: Path, out_path: Path,
                  ffmpeg: str, ffprobe: str, tmp_dir: Path | None = None) -> Path:
    """حذف الفترة [start, end) وإدخال مقطع بديل مكانها."""
    info = video_info(ffprobe, video)
    w, h, fps = info["width"], info["height"], info["fps"]
    duration = float(info.get("duration_sec") or 0)
    if end > duration:
        raise EditError(f"النهاية ({end:.1f}ث) تتجاوز مدة الفيديو ({duration:.1f}ث).")
    tmp_dir = tmp_dir or Path(tempfile.mkdtemp(prefix="edit_"))
    tmp_dir.mkdir(parents=True, exist_ok=True)

    head = tail = None
    parts = []
    if start > 0.05:
        head = tmp_dir / "head.mp4"
        cut_segment(video, 0.0, start, head, ffmpeg, w, h, fps)
        parts.append(head)
    repl_dur = end - start
    repl_clip = build_replacement_clip(replacement, repl_dur, w, h, fps, tmp_dir, ffmpeg, ffprobe)
    parts.append(repl_clip)
    if end < duration - 0.05:
        tail = tmp_dir / "tail.mp4"
        cut_segment(video, end, duration, tail, ffmpeg, w, h, fps)
        parts.append(tail)

    if len(parts) == 1:
        shutil.copy(parts[0], out_path)
        return out_path
    return concat_clips(parts, out_path, ffmpeg, tmp_dir)


def append_clip(video: Path, addition: Path, out_path: Path,
                ffmpeg: str, ffprobe: str, tmp_dir: Path | None = None) -> Path:
    """إلحاق مقطع (ملف أو مجلد وسائط) في نهاية الفيديو."""
    info = video_info(ffprobe, video)
    tmp_dir = tmp_dir or Path(tempfile.mkdtemp(prefix="edit_"))
    base_dur = float(info.get("duration_sec") or 0)
    add_info = probe_media(ffprobe, addition) if addition.is_file() else None
    add_dur = float(add_info.get("duration_sec") or 8.0) if add_info else 8.0
    main = tmp_dir / "main_norm.mp4"
    run_ffmpeg(ffmpeg, ["-i", str(video), *_encode_args(info["width"], info["height"], info["fps"]), str(main)])
    addition_clip = build_replacement_clip(addition, add_dur, info["width"], info["height"],
                                           info["fps"], tmp_dir, ffmpeg, ffprobe)
    return concat_clips([main, addition_clip], out_path, ffmpeg, tmp_dir)


def trim_video(video: Path, start: float, end: float, out_path: Path,
               ffmpeg: str, ffprobe: str) -> Path:
    """قص الفيديو ليقتصر على الفترة [start, end)."""
    info = video_info(ffprobe, video)
    return cut_segment(video, start, end, out_path, ffmpeg, info["width"], info["height"], info["fps"])


def _wav_to_float32(path: Path):
    """قراءة ملف WAV (16kHz أحادي s16) إلى مصفوفة float32 — يتجاوز PyAV تماماً."""
    import numpy as np
    with wave.open(str(path), "rb") as w:
        raw = w.readframes(w.getnframes())
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def find_existing_srt(video: Path) -> Path | None:
    """البحث عن ملف ترجمة جاهز بجانب الفيديو (من مشروع سابق مثلاً)."""
    candidates = [video.with_suffix(".srt"), video.parent / (video.stem + ".srt")]
    candidates += sorted(video.parent.glob("*.srt"))
    if video.parent.name == "final_render":
        candidates += sorted(video.parent.parent.glob("**/*.srt"))
    for c in candidates:
        if c.is_file() and c.stat().st_size > 0:
            return c
    return None


def auto_generate_srt(video: Path, out_srt: Path, ffmpeg: str,
                      model_size: str = "small", progress=None, cancel_event=None) -> Path:
    """توليد ترجمة SRT تلقائياً من صوت الفيديو (faster-whisper محلياً ومجاناً).
    أول مرة فقط: يُنزَّل نموذج التعرف على الكلام (~150MB لمقاس small).
    """
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        raise EditError("مكتبة الترجمة التلقائية غير مثبتة. شغّل: pip3 install faster-whisper")

    tmp_dir = Path(tempfile.mkdtemp(prefix="srtgen_"))
    audio = tmp_dir / "audio.wav"
    run_ffmpeg(ffmpeg, ["-i", str(video), "-vn", "-ac", "1", "-ar", "16000", str(audio)])

    if progress:
        progress(f"جاري تحميل نموذج التعرف على الكلام ({model_size})...")
    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    if progress:
        progress("جاري تفريغ صوت الفيديو نصياً (قد يستغرق بضع دقائق)...")
    samples = _wav_to_float32(audio)
    segments, _info = model.transcribe(samples, vad_filter=True, beam_size=1)

    out_srt.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for i, seg in enumerate(segments, 1):
        if cancel_event is not None and cancel_event.is_set():
            raise OperationCancelled("cancelled during transcription")
        text = (seg.text or "").strip()
        if not text:
            continue
        lines.append(f"{i}\n{_srt_time(seg.start)} --> {_srt_time(seg.end)}\n{text}\n")
    if not lines:
        raise EditError("لم يتمكن النموذج من التعرف على أي كلام في الفيديو.")
    out_srt.write_text("\n".join(lines), encoding="utf-8")
    shutil.rmtree(tmp_dir, ignore_errors=True)
    return out_srt


def extract_embedded_subs(video: Path, out_srt: Path, ffprobe: str, ffmpeg: str) -> Path | None:
    """استخراج ترجمة مدمجة داخل الفيديو إن وُجدت."""
    proc = subprocess.run(
        [ffprobe, "-v", "error", "-select_streams", "s", "-show_entries",
         "stream=index:stream_tags=language", "-of", "csv=p=0", str(video)],
        capture_output=True, text=True, timeout=60)
    if not proc.stdout.strip():
        return None
    try:
        run_ffmpeg(ffmpeg, ["-i", str(video), "-map", "0:s:0", str(out_srt)])
        return out_srt if out_srt.exists() and out_srt.stat().st_size > 0 else None
    except EditError:
        return None


# نسبة ارتفاع خط الترجمة من ارتفاع الفيديو (مقياس ASS الداخلي 288 سطراً)
SUB_SIZE_SCALES = {"صغير": 0.035, "متوسط": 0.05, "كبير": 0.065, "كبير جداً": 0.08}
# ألوان بصيغة ASS (&H00BBGGRR)
SUB_COLOURS = {
    "أبيض": "&H00FFFFFF",
    "أصفر": "&H0000E5FF",
    "سماوي": "&H00FFFF00",
}


def burn_subtitles(video: Path, srt_path: Path, out_path: Path, ffmpeg: str,
                   ffprobe: str | None = None, size_scale: float = 0.05,
                   colour: str = "&H00FFFFFF") -> Path:
    """حرق ملف ترجمة SRT على الفيديو بأسلوب واضح يدعم العربية.
    حجم الخط متناسب مع ارتفاع الفيديو (size_scale = نسبة الارتفاع، 0.05 ≈ 5%)."""
    if not srt_path.is_file():
        raise EditError(f"ملف الترجمة غير موجود: {srt_path}")
    ass_size = max(8, round(288 * size_scale))
    margin_v = max(6, round(288 * 0.045))
    work_dir = Path(tempfile.mkdtemp(prefix="srt_"))
    safe_srt = work_dir / "subs.srt"
    shutil.copy(srt_path, safe_srt)

    # SRT -> ASS then write the chosen style directly into the file.
    # force_style quoting is unreliable across ffmpeg builds, which silently
    # falls back to the default white style; a patched ASS file cannot fail.
    ass_file = work_dir / "subs.ass"
    run_ffmpeg(ffmpeg, ["-i", "subs.srt", "-f", "ass", "subs.ass"], cwd=work_dir)
    lines = ass_file.read_text(encoding="utf-8", errors="ignore").splitlines()
    if not any(ln.startswith("PlayResY:") for ln in lines):
        for i, ln in enumerate(lines):
            if ln.startswith("ScriptType:"):
                lines.insert(i + 1, "PlayResX: 384\nPlayResY: 288\nScaledBorderAndShadow: yes")
                break
    style_line = (f"Style: Default,Arial,{ass_size},{colour},&H00FFFFFF,"
                  "&H00000000,&H64000000,0,0,0,0,100,100,0,0,1,3,1,2,10,10,"
                  f"{margin_v},1")
    replaced = False
    for i, ln in enumerate(lines):
        if ln.startswith("Style:"):
            lines[i] = style_line
            replaced = True
            break
    if replaced:
        ass_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
        subs_arg = "subtitles=subs.ass"
    else:
        style = (f"FontName=Arial,FontSize={ass_size},PrimaryColour={colour},"
                 "OutlineColour=&H00000000,BorderStyle=1,Outline=3,Shadow=1,"
                 f"Alignment=2,MarginV={margin_v}")
        subs_arg = f"subtitles=subs.srt:force_style='{style}'"

    run_ffmpeg(ffmpeg, ["-i", str(video), "-vf", subs_arg, "-c:v", "libx264",
                        "-preset", "veryfast", "-crf", "20", "-c:a", "copy",
                        str(out_path)], cwd=work_dir)
    return out_path
