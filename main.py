#!/usr/bin/env python3
"""
🖥️ مصنع الفيديو الذكي — الواجهة الرسومية
=========================================
أدخل الموضوع، وتتولى الأداة الباقي:
معلومات موثقة → سكريبت ومخطط → صور ومقاطع مناسبة → تعليق صوتي وترجمة → فيديو MP4.
يعمل بدون أي مفاتيح مدفوعة (ويكيبيديا + ويكيميديا + Openverse + أرشيف الإنترنت + edge-tts).
مفاتيح Pexels/Pixabay اختيارية لجودة أعلى: export PEXELS_API_KEY="..."
"""

import traceback
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog

ROOT = Path(__file__).resolve().parent

VOICES = [
    "en-US-ChristopherNeural",
    "en-US-GuyNeural",
    "en-US-AriaNeural",
    "en-GB-RyanNeural",
    "ar-EG-ShakirNeural",
    "ar-SA-HamedNeural",
]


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

    def log_line(self, msg: str):
        self.log.config(state="normal")
        self.log.insert("end", f"{msg}\n")
        self.log.see("end")
        self.log.config(state="disabled")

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
        self.progress.start(12)
        self.status.set("جارٍ تنفيذ مراحل الإنتاج... قد يستغرق عدة دقائق.")

        def report(msg: str):
            self.root.after(0, lambda m=msg: self.log_line(m))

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
                )
                self.root.after(0, lambda r=result: self.done(r, media_only))
            except Exception as e:
                detail = traceback.format_exc()
                self.root.after(0, lambda err=str(e), det=detail: self.fail(err, det))

        import threading
        threading.Thread(target=worker, daemon=True).start()

    def done(self, result, media_only: bool):
        self.progress.stop()
        self.go.config(state="normal")
        self.go_media.config(state="normal")
        if media_only:
            self.status.set(f"اكتمل جمع الوسائط: {result}")
            messagebox.showinfo("اكتمل", f"تم جمع الوسائط في مجلد المشروع:\n{result}")
        else:
            self.status.set(f"اكتمل الفيديو: {result}")
            messagebox.showinfo("اكتمل", f"تم إنتاج الفيديو:\n{result}")

    def fail(self, msg: str, detail: str):
        self.progress.stop()
        self.go.config(state="normal")
        self.go_media.config(state="normal")
        self.status.set("تعذّر إكمال العملية: " + msg)
        messagebox.showerror("خطأ", msg + "\n\n" + detail[-2500:])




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

        ttk.Label(frame, text="مسار الاستبدال (ملف فيديو أو مجلد صور/مقاطع — للاستبدال والإلحاق)").pack(anchor="e")
        prow = ttk.Frame(frame)
        prow.pack(fill="x", pady=(2, 8))
        self.repl_path = tk.StringVar()
        ttk.Entry(prow, textvariable=self.repl_path).pack(side="right", fill="x", expand=True)
        ttk.Button(prow, text="اختيار", command=self.pick_repl).pack(side="left", padx=4)

        self.run_btn = ttk.Button(frame, text="تنفيذ التعديل", command=self.run)
        self.run_btn.pack(fill="x", ipady=8, pady=10)
        self.status = tk.StringVar(value="جاهز")
        ttk.Label(frame, textvariable=self.status, wraplength=680).pack(anchor="e")

        self.toggle_fields()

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
                    if srt is None:
                        srt = self.edits.auto_generate_srt(
                            video, tmp_dir / "auto.srt", ffmpeg,
                            progress=lambda m: self.win.after(0, lambda msg=m: self.status.set(msg)),
                        )
                        self.win.after(0, lambda: self.status.set("تم توليد الترجمة تلقائياً من صوت الفيديو"))
                    result = self.edits.burn_subtitles(video, srt, out_path, ffmpeg)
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
            except Exception as e:
                self.win.after(0, lambda err=str(e): self.fail(err))

        import threading
        threading.Thread(target=worker, daemon=True).start()

    def done(self, result):
        self.run_btn.config(state="normal")
        self.status.set(f"اكتمل: {result}")
        messagebox.showinfo("اكتمل", f"تم حفظ الفيديو المعدّل:\n{result}")

    def fail(self, msg):
        self.run_btn.config(state="normal")
        self.status.set("تعذّر التنفيذ: " + msg)
        messagebox.showerror("خطأ", msg)


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
