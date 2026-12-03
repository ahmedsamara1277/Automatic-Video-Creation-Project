#!/usr/bin/env python3
"""
🖥️ مصنع الفيديو الذكي — الواجهة الرسومية
=========================================
أدخل الموضوع، وتتولى الأداة الباقي:
معلومات موثقة → سكريبت ومخطط → صور ومقاطع مناسبة → تعليق صوتي وترجمة → فيديو MP4.
يعمل بدون أي مفاتيح مدفوعة (ويكيبيديا + ويكيميديا + Openverse + أرشيف الإنترنت + edge-tts).
مفاتيح Pexels/Pixabay اختيارية لجودة أعلى: export PEXELS_API_KEY="..."
"""

import threading
import time
import traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

from app import OperationCancelled

ROOT = Path(__file__).resolve().parent

VOICES = [
    "en-US-ChristopherNeural",
    "en-US-GuyNeural",
    "en-US-AriaNeural",
    "en-GB-RyanNeural",
    "ar-EG-ShakirNeural",
    "ar-SA-HamedNeural",
]


STAGE_NAMES = ["🔍 بحث", "📝 سكريبت", "🖼️ وسائط", "🎙️ صوت", "🎬 مونتاج", "✅ تصدير"]

_STAGE_HINTS = [
    ("المونتاج", 4),
    ("جارٍ جمع الصور", 2),
    ("جارٍ تفريغ", 3),
    ("🎙️", 3),
    ("💬", 3),
    ("📝", 1),
    ("📚", 0),
    ("📰", 0),
    ("استخراج مادة الفيديو المرجعي", 0),
]


def stage_from_message(msg: str):
    """تحديد رقم المرحلة من نص رسالة التقدم (أو None)."""
    for key, idx in _STAGE_HINTS:
        if key in msg:
            return idx
    return None


class TimelineBar(ttk.Frame):
    """شريط مراحل مرئي: ○ لم تبدأ / ⏳ جارية / ✅ انتهت."""

    ICONS = {"pending": "○", "current": "⏳", "done": "✅"}
    COLORS = {"pending": "#999999", "current": "#0a58ca", "done": "#1a7f37"}

    def __init__(self, master, stage_names=None, **kw):
        super().__init__(master, **kw)
        self.names = list(stage_names or STAGE_NAMES)
        self.states = ["pending"] * len(self.names)
        self.labels = []
        for name in self.names:
            lbl = ttk.Label(self, font=("Arial", 10, "bold"))
            lbl.pack(side="right", padx=8)
            self.labels.append(lbl)
        self.refresh()

    def mark_current(self, idx: int):
        for i in range(len(self.names)):
            self.states[i] = "done" if i < idx else ("current" if i == idx else "pending")
        self.refresh()

    def all_done(self):
        self.states = ["done"] * len(self.names)
        self.refresh()

    def reset(self):
        self.states = ["pending"] * len(self.names)
        self.refresh()

    def refresh(self):
        for lbl, name, st in zip(self.labels, self.names, self.states):
            lbl.config(text=f"{self.ICONS[st]} {name}", foreground=self.COLORS[st])


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("مصنع الفيديو الذكي | AI Video Factory 1.0")
        root.geometry("860x780")
        root.minsize(760, 680)

        self.topic = tk.StringVar(value="")
        self.duration = tk.StringVar(value="3")
        self.ratio = tk.StringVar(value="16:9")
        self.voice = tk.StringVar(value=VOICES[0])
        self.mode = tk.StringVar(value="وثائقي (شخصيات ومواضيع)")
        self.output = tk.StringVar(value=str(ROOT / "projects"))
        self.status = tk.StringVar(value="جاهز — اكتب الموضوع ثم اضغط إنتاج الفيديو")
        self.cancel_event = None
        self._t0 = None
        self.last_cancelled_project = None
        self._build()

    def _build(self):
        frame = ttk.Frame(self.root, padding=16)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="مصنع الفيديو الذكي", font=("Arial", 22, "bold")).pack(anchor="e")
        ttk.Label(frame, text="معلومات موثقة → سكريبت → صور وفيديو → صوت وترجمة → فيديو نهائي",
                  font=("Arial", 11)).pack(anchor="e", pady=(0, 14))

        ttk.Label(frame, text="موضوع الفيديو (مثال: السفينة تيتانيك)").pack(anchor="e")
        ttk.Entry(frame, textvariable=self.topic, justify="right", font=("Arial", 14)).pack(fill="x", pady=(4, 10))

        mode_row = ttk.Frame(frame)
        mode_row.pack(fill="x", pady=(0, 8))
        ttk.Label(mode_row, text="نوع الفيديو").pack(side="right", padx=6)
        ttk.Combobox(mode_row, textvariable=self.mode, width=34, state="readonly", values=[
            "وثائقي (شخصيات ومواضيع)",
            "خبر عاجل (أحدث الأخبار)",
            "إعادة إنتاج (فيديو مرجعي)",
        ]).pack(side="right")

        ttk.Label(frame, text="روابط مصادر إضافية — في وضع الخبر: مصادر يدوية، وفي وضع إعادة الإنتاج: رابط الفيديو المرجعي في السطر الأول").pack(anchor="e")
        self.urls = tk.Text(frame, height=4, wrap="word", font=("Arial", 11))
        self.urls.pack(fill="x", pady=(4, 10))

        ttk.Label(frame, text="توجيهات / زاوية التركيز (اختياري)").pack(anchor="e")
        self.instructions = tk.Text(frame, height=3, wrap="word", font=("Arial", 11))
        self.instructions.pack(fill="x", pady=(4, 10))

        row = ttk.Frame(frame)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text="المدة (دقائق)").pack(side="right", padx=6)
        ttk.Combobox(row, textvariable=self.duration, values=["1", "3", "5", "10"], width=6, state="readonly").pack(side="right")
        ttk.Label(row, text="الأبعاد").pack(side="right", padx=6)
        ttk.Combobox(row, textvariable=self.ratio, values=["16:9", "9:16", "1:1"], width=7, state="readonly").pack(side="right")
        ttk.Label(row, text="الصوت").pack(side="right", padx=6)
        ttk.Combobox(row, textvariable=self.voice, values=VOICES, width=26, state="readonly").pack(side="right")

        ttk.Label(frame, text="مجلد حفظ المشاريع").pack(anchor="e", pady=(8, 2))
        pathrow = ttk.Frame(frame)
        pathrow.pack(fill="x")
        ttk.Entry(pathrow, textvariable=self.output).pack(side="right", fill="x", expand=True)
        ttk.Button(pathrow, text="اختيار", command=self.choose).pack(side="left", padx=5)

        btns = ttk.Frame(frame)
        btns.pack(fill="x", pady=12)
        self.go = ttk.Button(btns, text="🎬 إنتاج الفيديو كاملاً", command=lambda: self.start(media_only=False))
        self.go.pack(side="right", fill="x", expand=True, ipady=8, padx=(8, 0))
        self.go_media = ttk.Button(btns, text="🖼️ جمع الوسائط فقط", command=lambda: self.start(media_only=True))
        self.go_media.pack(side="right", fill="x", expand=True, ipady=8)
        ttk.Button(btns, text="✂️ تعديل فيديو جاهز", command=self.open_editor).pack(side="right", fill="x", expand=True, ipady=8, padx=(8, 0))
        ttk.Button(btns, text="🧩 تركيب من ملفاتي", command=self.open_composer).pack(side="right", fill="x", expand=True, ipady=8)
        self.cancel_btn = ttk.Button(btns, text="⏹ إيقاف", command=self.cancel_run, state="disabled")
        self.cancel_btn.pack(side="left", ipady=8)

        ttk.Label(frame, text="مخطط المراحل:").pack(anchor="e", pady=(8, 0))
        self.timeline = TimelineBar(frame)
        self.timeline.pack(fill="x", pady=(2, 6))

        self.progress = ttk.Progressbar(frame, mode="indeterminate")
        self.progress.pack(fill="x", pady=(0, 8))

        ttk.Label(frame, text="سجل العمل:").pack(anchor="e")
        self.log = tk.Text(frame, height=9, wrap="word", font=("Arial", 10), state="disabled")
        self.log.pack(fill="both", expand=True)

        ttk.Label(frame, textvariable=self.status, wraplength=800).pack(anchor="e", pady=(6, 0))
        ttk.Label(frame, text="مهم: يحتاج FFmpeg في PATH أو بجانب الأداة. راجع السكريبت والمصادر والتراخيص قبل النشر.",
                  foreground="#8a4b08", wraplength=800).pack(anchor="e", pady=4)

    def choose(self):
        p = filedialog.askdirectory()
        if p:
            self.output.set(p)

    def open_editor(self):
        EditorWindow(self.root)

    def open_composer(self):
        ComposeWindow(self.root, self.output.get())

    def log_line(self, msg: str, timestamped: bool = False):
        prefix = ""
        if timestamped and self._t0 is not None:
            elapsed = max(0, int(time.time() - self._t0))
            prefix = f"[{elapsed // 60:02d}:{elapsed % 60:02d}] "
        self.log.config(state="normal")
        self.log.insert("end", f"{prefix}{msg}\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def on_progress(self, msg: str):
        self.log_line(msg, timestamped=True)
        idx = stage_from_message(msg)
        if idx is not None:
            self.timeline.mark_current(idx)
        self.status.set(msg)

    def cancel_run(self):
        if self.cancel_event is not None:
            self.cancel_event.set()
            self.cancel_btn.config(state="disabled")
            self.status.set("جارٍ إيقاف العملية عند أول نقطة آمنة...")

    def start(self, media_only: bool):
        from app.pipeline import create_video

        topic = self.topic.get().strip()
        if not topic:
            messagebox.showwarning("تنبيه", "اكتب موضوع الفيديو أولاً.")
            return
        urls = [x.strip() for x in self.urls.get("1.0", "end").splitlines() if x.strip()]
        inst = self.instructions.get("1.0", "end").strip()
        mode_map = {
            "وثائقي (شخصيات ومواضيع)": "documentary",
            "خبر عاجل (أحدث الأخبار)": "news",
            "إعادة إنتاج (فيديو مرجعي)": "reference",
        }
        mode = mode_map.get(self.mode.get(), "documentary")

        self.go.config(state="disabled")
        self.go_media.config(state="disabled")
        self.cancel_btn.config(state="normal")
        self.timeline.reset()
        self.progress.start(12)
        self._t0 = time.time()
        self.status.set("جارٍ تنفيذ مراحل الإنتاج... قد يستغرق عدة دقائق.")

        self.cancel_event = threading.Event()
        resume_dir = None
        if self.last_cancelled_project is not None:
            from app.pipeline import _slug
            if Path(self.last_cancelled_project).name.startswith(f"{_slug(topic)}_"):
                if messagebox.askyesno(
                        "استئناف؟",
                        "يوجد عمل سابق متوقف على نفس الموضوع.\n"
                        "هل تريد استئنافه (استخدام السكريبت والوسائط والصوت الذي جُمع بالفعل)؟"):
                    resume_dir = Path(self.last_cancelled_project)

        def report(msg: str):
            self.root.after(0, lambda m=msg: self.on_progress(m))

        def worker():
            try:
                result = create_video(
                    topic=topic,
                    source_urls=urls,
                    instructions=inst,
                    duration_min=int(self.duration.get()),
                    ratio=self.ratio.get(),
                    output_root=Path(self.output.get()),
                    voice_name=self.voice.get(),
                    media_only=media_only,
                    mode=mode,
                    progress=report,
                    cancel_event=self.cancel_event,
                    resume_dir=resume_dir,
                )
                self.root.after(0, lambda r=result: self.done(r, media_only))
            except OperationCancelled:
                self.root.after(0, self.cancelled)
            except Exception as e:
                detail = traceback.format_exc()
                self.root.after(0, lambda err=str(e), det=detail: self.fail(err, det))

        threading.Thread(target=worker, daemon=True).start()

    def done(self, result, media_only: bool):
        self._reset_buttons()
        self.timeline.all_done()
        if media_only:
            self.status.set(f"اكتمل جمع الوسائط: {result}")
            messagebox.showinfo("اكتمل", f"تم جمع الوسائط في مجلد المشروع:\n{result}")
        else:
            self.status.set(f"اكتمل الفيديو: {result}")
            messagebox.showinfo("اكتمل", f"تم إنتاج الفيديو:\n{result}")

    def fail(self, msg: str, detail: str):
        self._reset_buttons()
        self.status.set("تعذّر إكمال العملية: " + msg)
        messagebox.showerror("خطأ", msg + "\n\n" + detail[-2500:])

    def _reset_buttons(self):
        self.progress.stop()
        self.go.config(state="normal")
        self.go_media.config(state="normal")
        self.cancel_btn.config(state="disabled")

    def cancelled(self):
        self._reset_buttons()
        from app.pipeline import create_video
        self.last_cancelled_project = getattr(create_video, "last_project", None)
        self.status.set("تم الإيقاف — اضغط إنتاج الفيديو بنفس الموضوع للاستئناف.")
        messagebox.showinfo(
            "تم الإيقاف",
            "أُوقفت العملية عند نقطة آمنة.\n"
            "للاستئناف: اكتب نفس الموضوع واضغط إنتاج الفيديو، وسيُقترح عليك الاستئناف.\n"
            "أو اكتب موضوعاً آخر للبدء من جديد.")




class EditorWindow:
    """نافذة التعديلات البسيطة على فيديو مكتمل (قص، استبدال مشهد، caption، إلحاق)."""

    OPS = [
        "إضافة caption (ترجمة محروقة)",
        "قص مقطع (حذف فترة)",
        "استبدال مشهد",
        "إلحاق مقطع في النهاية",
    ]

    def __init__(self, master: tk.Tk):
        from app import edits

        self.edits = edits
        self.win = tk.Toplevel(master)
        self.win.title("تعديل فيديو جاهز | Quick Editor")
        self.win.geometry("720x560")
        self.win.grab_set()

        frame = ttk.Frame(self.win, padding=14)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="مسار الفيديو").pack(anchor="e")
        vrow = ttk.Frame(frame)
        vrow.pack(fill="x", pady=(2, 8))
        self.video_path = tk.StringVar()
        ttk.Entry(vrow, textvariable=self.video_path).pack(side="right", fill="x", expand=True)
        ttk.Button(vrow, text="اختيار", command=self.pick_video).pack(side="left", padx=4)

        ttk.Label(frame, text="نوع التعديل").pack(anchor="e")
        self.op = tk.StringVar(value=self.OPS[0])
        op_box = ttk.Combobox(frame, textvariable=self.op, values=self.OPS, state="readonly")
        op_box.pack(fill="x", pady=(2, 8))
        op_box.bind("<<ComboboxSelected>>", lambda e: self.toggle_fields())

        times = ttk.Frame(frame)
        times.pack(fill="x", pady=4)
        ttk.Label(times, text="البداية (مثال: 0:45)").pack(side="right", padx=6)
        self.start_time = tk.StringVar()
        ttk.Entry(times, textvariable=self.start_time, width=12).pack(side="right")
        ttk.Label(times, text="النهاية (مثال: 1:30)").pack(side="right", padx=6)
        self.end_time = tk.StringVar()
        ttk.Entry(times, textvariable=self.end_time, width=12).pack(side="right")

        ttk.Label(frame, text="ملف الترجمة SRT (للـ caption — فارغ = استخراج الترجمة المدمجة إن وُجدت)").pack(anchor="e")
        srow = ttk.Frame(frame)
        srow.pack(fill="x", pady=(2, 8))
        self.srt_path = tk.StringVar()
        ttk.Entry(srow, textvariable=self.srt_path).pack(side="right", fill="x", expand=True)
        ttk.Button(srow, text="اختيار", command=self.pick_srt).pack(side="left", padx=4)

        ttk.Label(frame, text="سرعة توليد الترجمة التلقائية (عند عدم وجود ملف SRT جاهز)").pack(anchor="e")
        self.caption_speed = tk.StringVar(value="متوازن (base)")
        ttk.Combobox(frame, textvariable=self.caption_speed, state="readonly", values=[
            "سريع جداً (tiny)",
            "متوازن (base)",
            "دقيق (small)",
        ]).pack(fill="x", pady=(2, 8))

        style_row = ttk.Frame(frame)
        style_row.pack(fill="x", pady=(2, 8))
        ttk.Label(style_row, text="حجم الترجمة").pack(side="right", padx=6)
        self.sub_size = tk.StringVar(value="متوسط")
        ttk.Combobox(style_row, textvariable=self.sub_size, state="readonly",
                     values=list(edits.SUB_SIZE_SCALES.keys()), width=12).pack(side="right")
        ttk.Label(style_row, text="لون الترجمة").pack(side="right", padx=6)
        self.sub_colour = tk.StringVar(value="أبيض")
        ttk.Combobox(style_row, textvariable=self.sub_colour, state="readonly",
                     values=list(edits.SUB_COLOURS.keys()), width=12).pack(side="right")

        ttk.Label(frame, text="مسار الاستبدال (ملف فيديو أو مجلد صور/مقاطع — للاستبدال والإلحاق)").pack(anchor="e")
        prow = ttk.Frame(frame)
        prow.pack(fill="x", pady=(2, 8))
        self.repl_path = tk.StringVar()
        ttk.Entry(prow, textvariable=self.repl_path).pack(side="right", fill="x", expand=True)
        ttk.Button(prow, text="اختيار", command=self.pick_repl).pack(side="left", padx=4)

        self.run_btn = ttk.Button(frame, text="تنفيذ التعديل", command=self.run)
        self.run_btn.pack(fill="x", ipady=8, pady=10)
        self.cancel_btn = ttk.Button(frame, text="⏹ إيقاف", command=self.cancel_run, state="disabled")
        self.cancel_btn.pack(fill="x", ipady=6)
        self.status = tk.StringVar(value="جاهز")
        ttk.Label(frame, textvariable=self.status, wraplength=680).pack(anchor="e")

        self.toggle_fields()

    def on_cancelled(self):
        self.run_btn.config(state="normal")
        self.cancel_btn.config(state="disabled")
        self.status.set("تم الإيقاف.")

    def cancel_run(self):
        if getattr(self, "cancel_event", None) is not None:
            self.cancel_event.set()
            self.cancel_btn.config(state="disabled")
            self.status.set("جارٍ الإيقاف...")

    def pick_video(self):
        p = filedialog.askopenfilename(filetypes=[("Video", "*.mp4 *.mov *.mkv *.webm"), ("All", "*.*")])
        if p:
            self.video_path.set(p)

    def pick_srt(self):
        p = filedialog.askopenfilename(filetypes=[("Subtitles", "*.srt"), ("All", "*.*")])
        if p:
            self.srt_path.set(p)

    def pick_repl(self):
        p = filedialog.askopenfilename(filetypes=[("Media", "*.mp4 *.mov *.webm *.jpg *.jpeg *.png"), ("All", "*.*")])
        if p:
            self.repl_path.set(p)
        else:
            p = filedialog.askdirectory()
            if p:
                self.repl_path.set(p)

    def toggle_fields(self):
        pass

    def run(self):
        from app import render as render_mod

        video = Path(self.video_path.get().strip())
        if not video.is_file():
            messagebox.showwarning("تنبيه", "اختر ملف فيديو صحيحاً.")
            return
        op = self.op.get()
        out_path = video.with_name(video.stem + "_edited.mp4")
        self.run_btn.config(state="disabled")
        self.cancel_btn.config(state="normal")
        self.cancel_event = threading.Event()
        self.status.set("جارٍ التنفيذ...")

        def worker():
            try:
                ffmpeg = render_mod.resolve_binary("ffmpeg", video.parent)
                ffprobe = render_mod.resolve_binary("ffprobe", video.parent)
                tmp_dir = video.parent / "_edit_tmp"
                if op == self.OPS[0]:
                    srt = Path(self.srt_path.get().strip()) if self.srt_path.get().strip() else None
                    if srt is None:
                        srt = self.edits.find_existing_srt(video)
                        if srt is not None:
                            self.win.after(0, lambda s=srt: self.status.set(f"تم العثور على ملف ترجمة جاهز: {s.name}"))
                    if srt is None:
                        srt = self.edits.extract_embedded_subs(video, tmp_dir / "extracted.srt", ffprobe, ffmpeg)
                        if srt is not None:
                            self.win.after(0, lambda: self.status.set("تم استخراج الترجمة المدمجة من الفيديو"))
                    if self.cancel_event.is_set():
                        raise OperationCancelled("cancelled")
                    if srt is None:
                        speed_map = {"سريع جداً (tiny)": "tiny", "متوازن (base)": "base", "دقيق (small)": "small"}
                        srt = self.edits.auto_generate_srt(
                            video, tmp_dir / "auto.srt", ffmpeg,
                            model_size=speed_map.get(self.caption_speed.get(), "base"),
                            cancel_event=self.cancel_event,
                            progress=lambda m: self.win.after(0, lambda msg=m: self.status.set(msg)),
                        )
                        self.win.after(0, lambda: self.status.set("تم توليد الترجمة تلقائياً من صوت الفيديو"))
                    if self.cancel_event.is_set():
                        raise OperationCancelled("cancelled")
                    result = self.edits.burn_subtitles(
                        video, srt, out_path, ffmpeg,
                        size_scale=self.edits.SUB_SIZE_SCALES.get(self.sub_size.get(), 0.05),
                        colour=self.edits.SUB_COLOURS.get(self.sub_colour.get(), "&H00FFFFFF"),
                    )
                elif op == self.OPS[1]:
                    start = self.edits.parse_time(self.start_time.get())
                    end = self.edits.parse_time(self.end_time.get())
                    result = self.edits.trim_video(video, start, end, out_path, ffmpeg, ffprobe)
                elif op == self.OPS[2]:
                    start = self.edits.parse_time(self.start_time.get())
                    end = self.edits.parse_time(self.end_time.get())
                    repl = Path(self.repl_path.get().strip())
                    result = self.edits.replace_scene(video, start, end, repl, out_path, ffmpeg, ffprobe, tmp_dir)
                else:
                    repl = Path(self.repl_path.get().strip())
                    result = self.edits.append_clip(video, repl, out_path, ffmpeg, ffprobe, tmp_dir)
                self.win.after(0, lambda r=result: self.done(r))
            except OperationCancelled:
                self.win.after(0, self.on_cancelled)
            except Exception as e:
                self.win.after(0, lambda err=str(e): self.fail(err))

        import threading
        threading.Thread(target=worker, daemon=True).start()

    def done(self, result):
        self.run_btn.config(state="normal")
        self.cancel_btn.config(state="disabled")
        self.status.set(f"اكتمل: {result}")
        messagebox.showinfo("اكتمل", f"تم حفظ الفيديو المعدّل:\n{result}")

    def fail(self, msg):
        self.run_btn.config(state="normal")
        self.cancel_btn.config(state="disabled")
        self.status.set("تعذّر التنفيذ: " + msg)
        messagebox.showerror("خطأ", msg)



class ComposeWindow:
    """نافذة "تركيب من ملفاتي": أنشئ فيديو من أي مزيج تملكه:
    سكريبت فقط / سكريبت + ملف صوتي / صور ومقاطع / كل ما سبق — والحقل الفارغ يُولَّد تلقائياً."""

    def __init__(self, master: tk.Tk, default_output: str):
        from app.pipeline import RATIOS

        self.win = tk.Toplevel(master)
        self.win.title("تركيب من ملفاتي | Compose from My Files")
        self.win.geometry("760x680")
        self.win.grab_set()

        frame = ttk.Frame(self.win, padding=14)
        frame.pack(fill="both", expand=True)

        ttk.Label(frame, text="عنوان الفيديو (اسم المشروع — يستخدم أيضاً كلماته المفتاحية عند جمع وسائط لك)",
                  wraplength=700, justify="right").pack(anchor="e")
        self.topic = tk.StringVar()
        ttk.Entry(frame, textvariable=self.topic, justify="right", font=("Arial", 13)).pack(fill="x", pady=(4, 10))

        ttk.Label(frame, text="السكريبت (اختياري — فارغ = يُولَّد تلقائياً من العنوان، أو حمّل ملفاً نصياً)").pack(anchor="e")
        srow = ttk.Frame(frame)
        srow.pack(fill="x", pady=(2, 4))
        ttk.Button(srow, text="📂 تحميل من ملف", command=self.load_script_file).pack(side="left")
        self.script_box = tk.Text(frame, height=8, wrap="word", font=("Arial", 11))
        self.script_box.pack(fill="both", pady=(2, 10))

        ttk.Label(frame, text="ملف صوتي جاهز (اختياري — فارغ = توليد صوت تلقائي؛ الترجمة تُستخرج من الصوت تلقائياً)").pack(anchor="e")
        arow = ttk.Frame(frame)
        arow.pack(fill="x", pady=(2, 8))
        self.audio_path = tk.StringVar()
        ttk.Entry(arow, textvariable=self.audio_path).pack(side="right", fill="x", expand=True)
        ttk.Button(arow, text="اختيار", command=self.pick_audio).pack(side="left", padx=4)

        ttk.Label(frame, text="مجلد صور/مقاطع تملكها (اختياري — فارغ = تنزيل وسائط تلقائياً)").pack(anchor="e")
        mrow = ttk.Frame(frame)
        mrow.pack(fill="x", pady=(2, 8))
        self.media_path = tk.StringVar()
        ttk.Entry(mrow, textvariable=self.media_path).pack(side="right", fill="x", expand=True)
        ttk.Button(mrow, text="اختيار", command=self.pick_media).pack(side="left", padx=4)

        opts = ttk.Frame(frame)
        opts.pack(fill="x", pady=4)
        self.ratio = tk.StringVar(value="16:9")
        self.voice = tk.StringVar(value=VOICES[0])
        ttk.Label(opts, text="الأبعاد").pack(side="right", padx=6)
        ttk.Combobox(opts, textvariable=self.ratio, values=list(RATIOS.keys()), width=7, state="readonly").pack(side="right")
        ttk.Label(opts, text="الصوت (إن لم ترفع ملفاً)").pack(side="right", padx=6)
        ttk.Combobox(opts, textvariable=self.voice, values=VOICES, width=24, state="readonly").pack(side="right")

        ttk.Label(frame, text="مجلد حفظ المشاريع").pack(anchor="e", pady=(8, 2))
        prow = ttk.Frame(frame)
        prow.pack(fill="x")
        self.output = tk.StringVar(value=default_output)
        ttk.Entry(prow, textvariable=self.output).pack(side="right", fill="x", expand=True)
        ttk.Button(prow, text="اختيار", command=self.pick_output).pack(side="left", padx=5)

        self.go_btn = ttk.Button(frame, text="🎬 تركيب الفيديو", command=self.run)
        self.go_btn.pack(fill="x", ipady=8, pady=10)
        self.cancel_btn = ttk.Button(frame, text="⏹ إيقاف", command=self.cancel_run, state="disabled")
        self.cancel_btn.pack(fill="x", ipady=6)
        ttk.Label(frame, text="مخطط المراحل:").pack(anchor="e", pady=(8, 0))
        self.timeline = TimelineBar(frame)
        self.timeline.pack(fill="x", pady=(2, 4))
        self.status = tk.StringVar(value="املأ ما تملكه فقط واترك الباقي فارغاً — سيُولَّد تلقائياً")
        ttk.Label(frame, textvariable=self.status, wraplength=700).pack(anchor="e")

    def on_cancelled(self):
        self.go_btn.config(state="normal")
        self.cancel_btn.config(state="disabled")
        self.status.set("تم الإيقاف — شغّل التركيب مرة أخرى بنفس العنوان للاستئناف.")

    def on_progress(self, msg: str):
        self.status.set(msg)
        idx = stage_from_message(msg)
        if idx is not None:
            self.timeline.mark_current(idx)

    def cancel_run(self):
        if getattr(self, "cancel_event", None) is not None:
            self.cancel_event.set()
            self.cancel_btn.config(state="disabled")
            self.status.set("جارٍ الإيقاف عند أول نقطة آمنة...")

    def load_script_file(self):
        p = filedialog.askopenfilename(filetypes=[("Text", "*.txt *.md"), ("All", "*.*")])
        if p:
            self.script_box.delete("1.0", "end")
            self.script_box.insert("1.0", Path(p).read_text(encoding="utf-8", errors="ignore"))

    def pick_audio(self):
        p = filedialog.askopenfilename(filetypes=[("Audio", "*.mp3 *.wav *.m4a *.aac *.ogg *.flac"), ("All", "*.*")])
        if p:
            self.audio_path.set(p)

    def pick_media(self):
        p = filedialog.askdirectory()
        if p:
            self.media_path.set(p)

    def pick_output(self):
        p = filedialog.askdirectory()
        if p:
            self.output.set(p)

    def run(self):
        from app.pipeline import create_video

        topic = self.topic.get().strip()
        if not topic:
            messagebox.showwarning("تنبيه", "اكتب عنوان الفيديو أولاً.")
            return
        script_text = self.script_box.get("1.0", "end").strip() or None
        audio = Path(self.audio_path.get().strip()) if self.audio_path.get().strip() else None
        media_dir = Path(self.media_path.get().strip()) if self.media_path.get().strip() else None
        if audio is not None and not audio.is_file():
            messagebox.showwarning("تنبيه", "الملف الصوتي غير موجود.")
            return
        if media_dir is not None and not media_dir.is_dir():
            messagebox.showwarning("تنبيه", "مجلد الوسائط غير موجود.")
            return
        if script_text is None and audio is None and media_dir is None:
            if not messagebox.askyesno(
                    "تأكيد",
                    "لم ترفع أي ملفات — سيتم توليد كل شيء تلقائياً من العنوان. متابعة؟"):
                return

        self.go_btn.config(state="disabled")
        self.cancel_btn.config(state="normal")
        self.timeline.reset()
        self.cancel_event = threading.Event()
        self.status.set("جارٍ التركيب... قد يستغرق عدة دقائق.")

        def report(msg: str):
            self.win.after(0, lambda m=msg: self.on_progress(m))

        def worker():
            try:
                result = create_video(
                    topic=topic,
                    duration_min=3,
                    ratio=self.ratio.get(),
                    output_root=Path(self.output.get()),
                    voice_name=self.voice.get(),
                    script_text=script_text,
                    audio_path=audio,
                    media_dir_src=media_dir,
                    cancel_event=self.cancel_event,
                    progress=report,
                )
                self.win.after(0, lambda r=result: self.done(r))
            except OperationCancelled:
                self.win.after(0, self.on_cancelled)
            except Exception as e:
                self.win.after(0, lambda err=str(e): self.fail(err))

        import threading
        threading.Thread(target=worker, daemon=True).start()

    def done(self, result):
        self.go_btn.config(state="normal")
        self.cancel_btn.config(state="disabled")
        self.timeline.all_done()
        self.status.set(f"اكتمل: {result}")
        messagebox.showinfo("اكتمل", f"تم إنتاج الفيديو:\n{result}")

    def fail(self, msg):
        self.go_btn.config(state="normal")
        self.cancel_btn.config(state="disabled")
        self.status.set("تعذّر التنفيذ: " + msg)
        messagebox.showerror("خطأ", msg)


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
