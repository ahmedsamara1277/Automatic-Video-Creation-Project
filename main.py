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


if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
