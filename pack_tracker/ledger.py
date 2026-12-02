"""The standalone app stores confirmed quantities and unresolved results locally."""
from __future__ import annotations

import hashlib
import sqlite3
from datetime import datetime
from pathlib import Path


UNKNOWN = "未识别类型"
LEGACY_TYPE_MAP = {
    "普通（蓝色）": "稀有", "RARE": "稀有",
    "史诗（紫色）": "史诗", "史詩": "史诗", "EPIC": "史诗",
    "传说（金色）": "传说", "傳說": "传说", "傳說級": "传说", "LEGENDARY": "传说",
}
SPARK_TYPES = ("稀有", "史诗", "传说")


def normalize_pack_type(pack_type: str) -> str:
    name = (pack_type or "").strip()
    key = "".join(name.split()).upper()
    if key in SPARK_TYPES:
        return key
    return LEGACY_TYPE_MAP.get(key, name or UNKNOWN)


def is_spark_pack(pack_type: str) -> bool:
    return normalize_pack_type(pack_type) in SPARK_TYPES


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
        self.db = sqlite3.connect(path, timeout=5.0)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA busy_timeout=5000")
        try:
            self.db.execute("PRAGMA journal_mode=WAL").fetchone()
        except sqlite3.OperationalError:
            # The current journal mode remains usable if WAL cannot be enabled.
            pass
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
            self.db.execute("""
                CREATE TABLE IF NOT EXISTS pack_type_counts (
                    pack_type TEXT PRIMARY KEY,
                    count INTEGER NOT NULL DEFAULT 0 CHECK (count >= 0),
                    is_spark INTEGER NOT NULL DEFAULT 0 CHECK (is_spark IN (0, 1)),
                    updated_at TEXT NOT NULL
                )
            """)
            for (original,) in self.db.execute("SELECT DISTINCT pack_type FROM entries").fetchall():
                name = normalize_pack_type(original)
                if name != original:
                    self.db.execute("UPDATE entries SET pack_type = ? WHERE pack_type IS ?", (name, original))
            if not self.db.execute("SELECT 1 FROM pack_type_counts LIMIT 1").fetchone():
                now = datetime.now().astimezone().isoformat(timespec="seconds")
                for row in self.db.execute("SELECT pack_type, SUM(quantity) FROM entries "
                                           "WHERE quantity IS NOT NULL GROUP BY pack_type"):
                    self._add_type_count(row[0], row[1], now)
            else:
                for original, count, updated_at in self.db.execute(
                        "SELECT pack_type, count, updated_at FROM pack_type_counts").fetchall():
                    name = normalize_pack_type(original)
                    if name != original:
                        self._add_type_count(name, count, updated_at)
                        self.db.execute("DELETE FROM pack_type_counts WHERE pack_type = ?", (original,))

    def _add_type_count(self, pack_type, quantity, now):
        self.db.execute("""
            INSERT INTO pack_type_counts (pack_type, count, is_spark, updated_at) VALUES (?, ?, ?, ?)
            ON CONFLICT(pack_type) DO UPDATE SET count = count + excluded.count,
                is_spark = excluded.is_spark, updated_at = max(updated_at, excluded.updated_at)
        """, (pack_type, quantity, int(is_spark_pack(pack_type)), now))

    def _remove_type_count(self, pack_type, quantity, now):
        self.db.execute("UPDATE pack_type_counts SET count = max(0, count - ?), updated_at = ? "
                        "WHERE pack_type = ?", (quantity, now, pack_type))
        self.db.execute("DELETE FROM pack_type_counts WHERE pack_type = ? AND count = 0", (pack_type,))

    def add(self, quantity, pack_type, reason, screenshot=None, quantity_screenshot=None):
        pack_type = normalize_pack_type(pack_type)
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        with self.db:
            self.db.execute(
                """INSERT INTO entries (created_at, quantity, pack_type, reason, screenshot_id, quantity_screenshot_id)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (now, quantity, pack_type, reason, attach_receipt(self.db, screenshot),
                 attach_receipt(self.db, quantity_screenshot)),
            )
            if quantity is not None:
                self._add_type_count(pack_type, quantity, now)

    def list(self):
        return self.db.execute("SELECT * FROM entries ORDER BY id DESC").fetchall()

    def type_counts(self) -> list[dict]:
        rows = self.db.execute("""
            SELECT pack_type, count, is_spark, updated_at FROM pack_type_counts
            ORDER BY CASE pack_type WHEN ? THEN 0 WHEN ? THEN 1 WHEN ? THEN 2
                                     WHEN ? THEN 4 ELSE 3 END,
                     count DESC, pack_type ASC
        """, (*SPARK_TYPES, UNKNOWN))
        return [dict(row) for row in rows]

    def spark_total(self) -> int:
        return self.db.execute("SELECT COALESCE(SUM(count), 0) FROM pack_type_counts WHERE is_spark = 1").fetchone()[0]

    def event_counts(self) -> list[dict]:
        return [row for row in self.type_counts() if not row["is_spark"] and row["pack_type"] != UNKNOWN]

    def reset_baseline(self):
        if self.db.execute("SELECT 1 FROM sqlite_master WHERE name='manual_reset' AND type='table'").fetchone():
            row = self.db.execute("SELECT baseline FROM manual_reset WHERE id=1").fetchone()
            if row is not None:
                return row[0]
        return None

    def confirm(self, entry_id, quantity):
        if quantity is None:
            return
        with self.db:
            row = self.db.execute(
                "UPDATE entries SET quantity = ?, reason = '已手动补填' WHERE id = ? AND quantity IS NULL "
                "RETURNING pack_type",
                (quantity, entry_id),
            ).fetchone()
            if row is not None:
                pack_type = normalize_pack_type(row["pack_type"])
                if pack_type != row["pack_type"]:
                    self.db.execute("UPDATE entries SET pack_type = ? WHERE id = ?", (pack_type, entry_id))
                now = datetime.now().astimezone().isoformat(timespec="seconds")
                self._add_type_count(pack_type, quantity, now)

    def update_entry(self, entry_id, quantity, pack_type) -> bool:
        if type(quantity) is not int or quantity <= 0:
            raise sqlite3.IntegrityError("数量必须为正整数。")
        pack_type = normalize_pack_type(pack_type)
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            row = self.db.execute("SELECT quantity, pack_type, reason FROM entries WHERE id = ?",
                                  (entry_id,)).fetchone()
            if row is None:
                return False
            reason = "已手动补填" if row["quantity"] is None else row["reason"]
            self.db.execute("UPDATE entries SET quantity = ?, pack_type = ?, reason = ? WHERE id = ?",
                            (quantity, pack_type, reason, entry_id))
            if row["quantity"] is not None:
                self._remove_type_count(row["pack_type"], row["quantity"], now)
            self._add_type_count(pack_type, quantity, now)
            return True

    def _delete(self, entry_id, *, pending_only):
        with self.db:
            row = self.db.execute("DELETE FROM entries WHERE id = ? AND (quantity IS NULL OR NOT ?) "
                                  "RETURNING quantity, pack_type, screenshot_id, quantity_screenshot_id",
                                  (entry_id, pending_only)).fetchone()
            if row is None:
                return False
            if row["quantity"] is not None:
                now = datetime.now().astimezone().isoformat(timespec="seconds")
                self._remove_type_count(row["pack_type"], row["quantity"], now)
            manual_columns = {column[1] for column in self.db.execute("PRAGMA table_info(manual_adjustments)")}
            manual_refs = [f"manual_adjustments.{column} = pack_screenshots.digest"
                           for column in ("screenshot_id", "quantity_screenshot_id") if column in manual_columns]
            cleanup = """DELETE FROM pack_screenshots WHERE digest IN (?, ?)
                         AND NOT EXISTS (SELECT 1 FROM entries WHERE screenshot_id = pack_screenshots.digest
                                         OR quantity_screenshot_id = pack_screenshots.digest)"""
            if manual_refs:
                # Existing installations can share screenshot blobs with the uploader's manual counter.
                cleanup += " AND NOT EXISTS (SELECT 1 FROM manual_adjustments WHERE " + " OR ".join(manual_refs) + ")"
            self.db.execute(cleanup, (row["screenshot_id"], row["quantity_screenshot_id"]))
            return True

    def delete(self, entry_id) -> bool:
        return self._delete(entry_id, pending_only=False)

    def dismiss(self, entry_id):
        self._delete(entry_id, pending_only=True)

    def close(self):
        self.db.close()
