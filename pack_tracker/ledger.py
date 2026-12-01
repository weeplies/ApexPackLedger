"""The standalone app stores confirmed quantities and unresolved results locally."""
import hashlib
import sqlite3
from datetime import datetime
from pathlib import Path


def prepare_screenshots(db, table):
    db.execute("""CREATE TABLE IF NOT EXISTS pack_screenshots (
        digest TEXT PRIMARY KEY, webp BLOB, uploaded INTEGER NOT NULL DEFAULT 0,
        retry_at REAL NOT NULL DEFAULT 0, attempts INTEGER NOT NULL DEFAULT 0)""")
    columns = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
    for column in ("screenshot_id", "quantity_screenshot_id"):
        if column not in columns:
            db.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")


def attach_receipt(db, data):
    if data is None:
        return None
    digest = hashlib.sha256(data).hexdigest()
    db.execute("""INSERT INTO pack_screenshots(digest,webp) VALUES (?,?)
                  ON CONFLICT(digest) DO UPDATE SET webp=excluded.webp""", (digest, data))
    return digest


class Ledger:
    def __init__(self, path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS entries (
                    id INTEGER PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    quantity INTEGER CHECK (quantity > 0),
                    pack_type TEXT NOT NULL,
                    reason TEXT NOT NULL
                )
            """)

            prepare_screenshots(self.db, "entries")

    def add(self, quantity, pack_type, reason, screenshot=None, quantity_screenshot=None):
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        with self.db:
            self.db.execute(
                """INSERT INTO entries (created_at, quantity, pack_type, reason, screenshot_id, quantity_screenshot_id)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (now, quantity, pack_type, reason, attach_receipt(self.db, screenshot),
                 attach_receipt(self.db, quantity_screenshot)),
            )

    def list(self):
        return self.db.execute("SELECT * FROM entries ORDER BY id DESC").fetchall()

    def reset_baseline(self):
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE name='manual_reset' AND type='table'").fetchone():
            row = self.db.execute("SELECT baseline FROM manual_reset WHERE id=1").fetchone()
            if row is not None:
                return row[0]
        return None

    def confirm(self, entry_id, quantity):
        with self.db:
            self.db.execute(
                "UPDATE entries SET quantity = ?, reason = '已手动补填' WHERE id = ? AND quantity IS NULL",
                (quantity, entry_id),
            )

    def dismiss(self, entry_id):
        with self.db:
            self.db.execute("DELETE FROM entries WHERE id = ? AND quantity IS NULL", (entry_id,))

    def close(self):
        self.db.close()
