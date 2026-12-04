#!/usr/bin/env python3
"""
🎙️ Voice (التعليق الصوتي والترجمة)
===================================
توليد تعليق صوتي واقعي عبر edge-tts (مجاني) على دفعات متوازية،
قياس مدة كل دفعة عبر ffprobe، بناء ملف ترجمة SRT متزامن،
ودمج الكل في ملف صوتي واحد voice.wav.
"""

import asyncio
import subprocess
from pathlib import Path

try:
    import edge_tts
except ImportError:
    edge_tts = None


class VoiceError(RuntimeError):
    pass


def _run_ffmpeg(ffmpeg: str, args: list[str]) -> None:
    proc = subprocess.run([ffmpeg, "-y", "-hide_banner", "-loglevel", "error", *args],
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise VoiceError(f"فشل ffmpeg: {proc.stderr[-500:]}")


def _probe_duration(ffprobe: str, path: Path) -> float:
    try:
        proc = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
            capture_output=True, text=True, timeout=60,
        )
        return float(proc.stdout.strip())
    except Exception:
        return 0.0


def _srt_time(seconds: float) -> str:
    hrs = int(seconds // 3600)
    mins = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int(round((seconds - int(seconds)) * 1000))
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def _split_chunks(text: str, max_chars: int = 900) -> list[str]:
    chunks: list[str] = []
    cur = ""
    for para in text.split("\n"):
        para = para.strip()
        while len(para) > max_chars:
            cut = para.rfind(". ", 0, max_chars)
            cut = cut + 1 if cut > 0 else max_chars
            if cur:
                chunks.append(cur.strip())
                cur = ""
            chunks.append(para[:cut].strip())
            para = para[cut:].strip()
        if para:
            if len(cur) + len(para) + 1 > max_chars and cur:
                chunks.append(cur.strip())
                cur = para
            else:
                cur = f"{cur} {para}".strip() if cur else para
    if cur:
        chunks.append(cur.strip())
    return [c for c in chunks if c]


async def _synth_all(chunks: list[str], tmp_dir: Path, voice: str, concurrency: int = 3) -> list[Path]:
    semaphore = asyncio.Semaphore(concurrency)

    async def synth(text: str, out_path: Path) -> None:
        async with semaphore:
            await edge_tts.Communicate(text, voice).save(str(out_path))

    tasks = [synth(text, tmp_dir / f"chunk_{i:04d}.mp3") for i, text in enumerate(chunks)]
    await asyncio.gather(*tasks)
    return [tmp_dir / f"chunk_{i:04d}.mp3" for i in range(len(chunks))]


def generate_voiceover(narration_text: str, tmp_dir: Path, voice: str,
                       ffmpeg: str, ffprobe: str, progress=None) -> tuple[Path, Path, float, list[float]]:
    """توليد voice.wav و subtitles.srt من النص، وإرجاع المدة والمدد الجزئية."""
    if edge_tts is None:
        raise VoiceError("مكتبة edge-tts غير مثبتة. شغّل: pip3 install edge-tts")

    tmp_dir.mkdir(parents=True, exist_ok=True)
    chunks = _split_chunks(narration_text)
    if progress:
        progress(f"توليد {len(chunks)} دفعة صوتية بالصوت {voice}...")

    mp3_paths = asyncio.run(_synth_all(chunks, tmp_dir, voice))

    durations = [_probe_duration(ffprobe, p) for p in mp3_paths]
    if any(d <= 0 for d in durations):
        raise VoiceError("تعذر قياس مدة مقاطع الصوت المولّدة.")

    srt_lines = []
    subtitles: list[tuple[str, float, float]] = []
    cursor = 0.0
    for i, (text, dur) in enumerate(zip(chunks, durations), 1):
        srt_lines.append(f"{i}\n{_srt_time(cursor)} --> {_srt_time(cursor + dur)}\n{text}\n")
        subtitles.append((text, cursor, cursor + dur))
        cursor += dur
    total = cursor

    srt_path = tmp_dir / "subtitles.srt"
    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")

    concat_txt = tmp_dir / "audio_concat.txt"
    concat_txt.write_text("".join(f"file '{p.resolve()}'\n" for p in mp3_paths), encoding="utf-8")
    wav_path = tmp_dir / "voice.wav"
    _run_ffmpeg(ffmpeg, ["-f", "concat", "-safe", "0", "-i", str(concat_txt),
                         "-ar", "44100", "-ac", "2", str(wav_path)])
    return wav_path, srt_path, total, durations
