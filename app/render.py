#!/usr/bin/env python3
"""
🎬 Render (محرك المونتاج)
=========================
تجميع الفيديو من الأصول البصرية عبر ffmpeg:
- حركة Ken Burns آمنة: zoompan للتكبير/التصغير بأبعاد إطار ثابتة،
  وكروب بموضع متغير فقط للتحريك الأفقي (يحل خطأ libx264 Invalid argument).
- خلفية مموّهة للصور ذات الأبعاد غير المناسبة.
- دمج المقاطع، مزامنة التعليق الصوتي، موسيقى خلفية مع خفض تلقائي،
  وملف ترجمة SRT بجانب الإخراج.
"""

import subprocess
from pathlib import Path

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXTS = {".mp4", ".mov", ".webm", ".ogv"}
MOTIONS = ["zoom_in", "pan_right", "zoom_out", "pan_left"]


class RenderError(RuntimeError):
    pass


def resolve_binary(name: str, project_dir: Path | None = None) -> str:
    """إيجاد ffmpeg/ffprobe: مجلد المشروع أولاً ثم PATH."""
    import shutil
    candidates = []
    if project_dir:
        candidates.append(project_dir / name)
        candidates.append(project_dir / (name + ".exe"))
    tool_root = Path(__file__).resolve().parent.parent
    candidates.append(tool_root / name)
    candidates.append(tool_root / (name + ".exe"))
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    found = shutil.which(name)
    if found:
        return found
    raise RenderError(f"لم يتم العثور على {name}. ضع الملف بجانب السكريبت أو ثبّته (brew install ffmpeg).")


def run_cmd(ffmpeg: str, args: list[str], timeout_sec: int = 900) -> None:
    proc = subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *args],
                          capture_output=True, text=True, timeout=timeout_sec)
    if proc.returncode != 0:
        raise RenderError(f"فشل تنفيذ ffmpeg:\n{proc.stderr[-1200:]}")


def probe_media(ffprobe: str, path: Path) -> dict | None:
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height:format=duration",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=60,
        )
        import json
        data = json.loads(proc.stdout)
        stream = (data.get("streams") or [{}])[0]
        duration = data.get("format", {}).get("duration")
        return {
            "width": int(stream.get("width") or 0),
            "height": int(stream.get("height") or 0),
            "duration_sec": float(duration) if duration else None,
        }
    except Exception:
        return None


def build_motion_filter(motion: str, duration_sec: float, src_w: int, src_h: int,
                        fps: int, out_w: int, out_h: int) -> str:
    """فلتر حركة سلس بأبعاد إخراج ثابتة (متوافق مع libx264 في ffmpeg الحديث)."""
    dur = max(duration_sec, 1.0)
    aspect = src_w / max(src_h, 1)
    target_aspect = out_w / out_h

    if aspect < target_aspect * 0.7 or aspect > target_aspect * 1.4:
        return (
            f"[0:v]scale={out_w}:{out_h},boxblur=25:10[bg];"
            f"[0:v]scale=-2:{out_h}[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,fps={fps},format=yuv420p"
        )

    overscan_w = int((out_w * 1.15) // 2 * 2)
    overscan_h = int((out_h * 1.15) // 2 * 2)
    base = f"scale={overscan_w}:{overscan_h}:force_original_aspect_ratio=increase,crop={overscan_w}:{overscan_h}"

    if motion in ("zoom_in", "zoom_out"):
        frames = max(int(dur * fps), 1)
        if motion == "zoom_in":
            z = f"1+0.10*on/{frames}"
        else:
            z = f"max(1.10-0.10*on/{frames},1.001)"
        return (
            f"{base},zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
            f":d=1:s={out_w}x{out_h}:fps={fps},setsar=1,format=yuv420p"
        )

    if motion == "pan_right":
        x = f"'(iw-ow)*t/{dur}'"
    else:
        x = f"'(iw-ow)*(1-t/{dur})'"
    return (
        f"{base},crop={out_w}:{out_h}:x={x}:y='(ih-oh)/2',setsar=1,fps={fps},format=yuv420p"
    )


def assemble_base_video(assets: list[tuple[Path, dict]], tmp_dir: Path, out_base: Path,
                        target_sec: float, fps: int, out_w: int, out_h: int,
                        ffmpeg: str, ffprobe: str, progress=None) -> Path:
    """إخراج مقطع موحّد لكل أصل ثم دمجها في فيديو أساس صامت."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    count = max(len(assets), 1)
    per_item = target_sec / count
    img_sec = round(min(12.0, max(3.5, per_item)), 2)
    vid_sec = round(min(10.0, max(3.0, per_item)), 2)

    clips: list[Path] = []
    for idx, (src, info) in enumerate(assets):
        clip = tmp_dir / f"seg_{idx:04d}.mp4"
        ext = src.suffix.lower()
        if ext in IMAGE_EXTS:
            motion = MOTIONS[idx % len(MOTIONS)]
            vf = build_motion_filter(motion, img_sec, info["width"], info["height"], fps, out_w, out_h)
            if "[" in vf:
                run_cmd(ffmpeg, ["-threads", "2", "-loop", "1", "-i", str(src), "-t", str(img_sec),
                                 "-filter_complex", vf, "-c:v", "libx264", "-preset", "ultrafast",
                                 "-crf", "20", str(clip)])
            else:
                run_cmd(ffmpeg, ["-threads", "2", "-loop", "1", "-i", str(src), "-t", str(img_sec),
                                 "-vf", vf, "-c:v", "libx264", "-preset", "ultrafast",
                                 "-crf", "20", str(clip)])
        else:
            dur = float(info.get("duration_sec") or vid_sec)
            clip_len = min(vid_sec, dur)
            start = round(min(max(0.0, dur * 0.1), max(0.0, dur - clip_len)), 2)
            vf = (f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase,"
                  f"crop={out_w}:{out_h},setsar=1,fps={fps},format=yuv420p")
            run_cmd(ffmpeg, ["-threads", "2", "-ss", str(start), "-t", str(clip_len), "-i", str(src),
                             "-vf", vf, "-an", "-c:v", "libx264", "-preset", "ultrafast",
                             "-crf", "20", str(clip)])
        clips.append(clip)
        if progress and idx % 5 == 0:
            progress(f"مونتاج {idx + 1}/{len(assets)}")

    concat_txt = tmp_dir / "concat.txt"
    concat_txt.write_text("".join(f"file '{c.resolve()}'\n" for c in clips), encoding="utf-8")
    run_cmd(ffmpeg, ["-f", "concat", "-safe", "0", "-i", str(concat_txt), "-c", "copy", str(out_base)])
    return out_base


def finalize_render(base_video: Path, voice_wav: Path, out_mp4: Path,
                    music_path: Path | None, ffmpeg: str, ducking: bool = True) -> None:
    """دمج الفيديو الأساسي مع التعليق الصوتي والموسيقى مع خفض تلقائي."""
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    if music_path and music_path.is_file():
        if ducking:
            fc = ("[2:a]volume=0.35,aloop=loop=-1:size=2e+09[m];"
                  "[1:a]asplit=2[sc][mix];"
                  "[sc]sidechaincompress=threshold=0.03:ratio=12:attack=50:release=600[duck];"
                  "[m][duck]sidechaincompress=threshold=0.02:ratio=6[comp];"
                  "[mix][comp]amix=inputs=2:duration=first:normalize=0[aout]")
            run_cmd(ffmpeg, ["-stream_loop", "-1", "-i", str(base_video), "-i", str(voice_wav),
                             "-i", str(music_path), "-filter_complex", fc,
                             "-map", "0:v", "-map", "[aout]", "-c:v", "copy",
                             "-c:a", "aac", "-b:a", "192k", "-shortest", str(out_mp4)])
        else:
            run_cmd(ffmpeg, ["-stream_loop", "-1", "-i", str(base_video), "-i", str(voice_wav),
                             "-stream_loop", "-1", "-i", str(music_path),
                             "-filter_complex", "[2:a]volume=0.2[m];[1:a][m]amix=inputs=2:duration=first:normalize=0[aout]",
                             "-map", "0:v", "-map", "[aout]", "-c:v", "copy",
                             "-c:a", "aac", "-b:a", "192k", "-shortest", str(out_mp4)])
    else:
        run_cmd(ffmpeg, ["-stream_loop", "-1", "-i", str(base_video), "-i", str(voice_wav),
                         "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                         "-c:a", "aac", "-b:a", "192k", "-shortest", str(out_mp4)])
