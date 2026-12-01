"""Local compressed reward & quantity screenshot receipts stored in SQLite."""
import hashlib
import os
import sqlite3
from contextlib import closing
from pathlib import Path
from threading import Event

from screenshot_view import show_screenshot


class PackReceipts:
    """Read-only local SQLite receipt viewer (100% offline by default)."""

    def __init__(self, database):
        self.database = Path(database)
        self.stop = Event()
        self.wake = Event()

    def load(self, digest):
        try:
            with closing(sqlite3.connect(self.database)) as db:
                row = db.execute("SELECT webp FROM pack_screenshots WHERE digest=?", (digest,)).fetchone()
        except sqlite3.Error:
            row = None
        if row and row[0] and hashlib.sha256(row[0]).hexdigest() == digest:
            return row[0], "本机截图"
        raise ValueError("本机账本中未找到对应截图。")

    def show(self, parent, digest, label="开箱奖励"):
        show_screenshot(parent, label + "截图", f"{label}-{digest[:12]}.webp", lambda: self.load(digest))

    def close(self):
        self.stop.set()
        self.wake.set()
