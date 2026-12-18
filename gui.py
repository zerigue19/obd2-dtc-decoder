#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
واجهة Tkinter بسيطة لـ obd2-dtc-decoder.
Developer: Zeraig Amine — MIT License.
التشغيل: python gui.py   (الـ CLI في obd2_dtc_decoder.py يعمل دون واجهة)
استيراد هذا الملف لا يفتح أي نافذة؛ النافذة تُنشأ فقط داخل main().
"""

from obd2_dtc_decoder import DEVELOPER, decode_code, format_text


def build_app(root):
    """بناء عناصر الواجهة داخل نافذة Tk موجودة. يعيد دالة الفحص."""
    import tkinter as tk
    from tkinter import scrolledtext

    root.title(f"OBD-II DTC Decoder — {DEVELOPER}")
    root.geometry("640x520")

    tk.Label(root, text="أدخل كود العطل (مثال P0300) / Enter DTC code:",
             font=("Arial", 12)).pack(pady=(12, 4))
    entry = tk.Entry(root, font=("Consolas", 14), justify="center", width=18)
    entry.pack(pady=4)
    entry.focus_set()

    output = scrolledtext.ScrolledText(root, wrap="word", font=("Arial", 11),
                                       width=72, height=20)
    output.pack(padx=12, pady=8, fill="both", expand=True)
    output.configure(state="disabled")

    def on_decode(_event=None):
        result = decode_code(entry.get())
        output.configure(state="normal")
        output.delete("1.0", "end")
        output.insert("1.0", format_text(result))
        output.configure(state="disabled")

    tk.Button(root, text="فك الكود / Decode", font=("Arial", 12),
              command=on_decode).pack(pady=4)
    entry.bind("<Return>", on_decode)
    tk.Label(root, text=f"Developer: {DEVELOPER} — MIT License",
             font=("Arial", 9)).pack(pady=(2, 10))
    return on_decode


def main() -> int:
    import tkinter as tk

    root = tk.Tk()
    build_app(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
