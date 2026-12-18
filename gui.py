#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Simple Tkinter GUI for obd2-dtc-decoder.
Developer: Zeraig Amine — MIT License.
Run: python gui.py   (the CLI in obd2_dtc_decoder.py works without a GUI)
Importing this module does not open any window; the window is created
only inside main().
"""

from obd2_dtc_decoder import DEVELOPER, decode_code, format_text


def build_app(root):
    """Build the widgets inside an existing Tk window. Returns the
    decode callback."""
    import tkinter as tk
    from tkinter import scrolledtext

    root.title(f"OBD-II DTC Decoder — {DEVELOPER}")
    root.geometry("640x520")

    tk.Label(root, text="Enter DTC code (e.g. P0300):",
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

    tk.Button(root, text="Decode", font=("Arial", 12),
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
