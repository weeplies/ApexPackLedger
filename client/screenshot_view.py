"""View and export the same compressed bytes without another network request."""
import tkinter as tk
from io import BytesIO
from pathlib import Path
from queue import Empty, Queue
from threading import Thread
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

from appearance import BACKGROUND, INK, INSET


def show_screenshot(parent, title, filename, load):
    window = tk.Toplevel(parent, background=BACKGROUND)
    window.title(title)
    window.transient(parent.winfo_toplevel())
    actions = ttk.Frame(window, padding=(10, 6))
    actions.pack(fill="x", side="bottom")
    status = ttk.Label(actions, text="正在读取截图…", background=BACKGROUND, foreground=INK)
    picture = ttk.Label(window, anchor="center", padding=4, background=INSET)
    picture.pack(expand=True, fill="both")
    results = Queue()
    payload = None

    def download():
        target = filedialog.asksaveasfilename(parent=window, initialfile=filename,
                    defaultextension=".webp", filetypes=[("WebP 截图", "*.webp")])
        if target:
            try:
                Path(target).write_bytes(payload)
            except OSError as exc:
                messagebox.showerror("保存失败", str(exc), parent=window)
            else:
                status.configure(text="已下载到所选位置")

    button = ttk.Button(actions, text="下载压缩图", command=download, state="disabled")
    button.pack(side="right")
    status.pack(side="left", fill="x", expand=True)
    retry = ttk.Button(actions, text="重试", command=lambda: start())
    timer = None

    def read():
        try:
            data, origin = load()
            with Image.open(BytesIO(data)) as image:
                image.thumbnail(bounds, Image.Resampling.LANCZOS)
                display = image.convert("RGB")
            results.put((data, origin, display))
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
            results.put((None, str(exc) or "截图读取失败", None))

    def receive():
        nonlocal payload, timer
        timer = None
        try:
            payload, source, image = results.get_nowait()
        except Empty:
            timer = window.after(40, receive)
            return
        if payload is None:
            status.configure(text="暂时无法读取 · " + source)
            retry.pack(side="right", before=status, padx=(0, 6))
            retry.focus_set()
            return
        picture.image = ImageTk.PhotoImage(image, master=window)
        picture.configure(image=picture.image)
        status.configure(text=f"{source} · WebP · {len(payload) / 1024:.0f} KB")
        button.configure(state="normal")

    bounds = (max(160, window.winfo_screenwidth()-80), max(100, window.winfo_screenheight()-160))
    window.minsize(min(390, bounds[0]), min(140, bounds[1]))
    def start():
        nonlocal timer
        if timer is not None:
            return
        retry.pack_forget()
        status.configure(text="正在读取截图…")
        Thread(target=read, daemon=True, name="screenshot-view").start()
        timer = window.after(10, receive)

    def cancel(event):
        if event.widget is window and timer is not None:
            window.after_cancel(timer)

    window.bind("<Destroy>", cancel)
    start()
    return window
