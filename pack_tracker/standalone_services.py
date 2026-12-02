"""Local screenshot access and the standalone release link."""
import hashlib
import os
import re
import sqlite3
import tkinter as tk
import webbrowser
from contextlib import closing
from pathlib import Path
from threading import Event
from tkinter import ttk

from appearance import FONT, MUTED, SIDEBAR
from screenshot_view import show_screenshot

STANDALONE_VERSION = "1.2.1"
RELEASES_URL = os.environ.get("APEX_RELEASES_URL", "https://github.com/weeplies/ApexPackLedger/releases")


class LocalPackReceipts:
    def __init__(self, database):
        self.database = Path(database).resolve()
        self.wake = Event()

    def load(self, digest):
        if not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("截图编号无效。")
        try:
            with closing(sqlite3.connect(self.database.as_uri() + "?mode=ro", uri=True)) as db:
                row = db.execute("SELECT webp FROM pack_screenshots WHERE digest=?", (digest,)).fetchone()
        except sqlite3.Error as exc:
            raise ValueError("无法读取本机截图存档。") from exc
        if not row or not row[0]:
            raise ValueError("本机没有这张截图。")
        if hashlib.sha256(row[0]).hexdigest() != digest:
            raise ValueError("本机截图校验失败。")
        return row[0], "本机截图"

    def show(self, parent, digest, label="开箱奖励"):
        show_screenshot(parent, label + "截图", f"{label}-{digest[:12]}.webp", lambda: self.load(digest))

    def close(self):
        pass


def standalone_update_button(sidebar, _product, _close, _busy):
    tk.Label(sidebar, text=f"v{STANDALONE_VERSION}", bg=SIDEBAR, fg=MUTED, font=(FONT, 8), anchor="w").pack(
        side="bottom", fill="x", padx=22, pady=(1, 7))
    button = ttk.Button(sidebar, text="检查更新", style="Nav.TButton", command=lambda: webbrowser.open(RELEASES_URL))
    button.pack(side="bottom", fill="x", padx=13, pady=3)
    return button
