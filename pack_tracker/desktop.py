"""Local Windows app for passive batch counting and offline replay."""
import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import sqlite3
import tkinter as tk
from dataclasses import asdict
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic
from tkinter import filedialog, messagebox, simpledialog, ttk

import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from appearance import (
    ACCENT, BACKGROUND, BLUE_TILE, FONT, INK, LINE, MUTED, NUMBERS, PAPER, PINK_TILE, SIDEBAR, STRIPE, WARN,
    Card, configure_style, icon_image, monitor_indicator, set_window_icon, site_brand, surface_label,
    table_scrollbars,
)
from capture import acquire_instance, enable_dpi_awareness, foreground_apex_window, grab_client, release_instance
from app_update import update_button
from pack_tracker.ledger import Ledger
from pack_receipts import PackReceipts
from screenshot_codec import compressed

TITLE = "Apex 开箱计数器"
PROBE_INTERVAL = 0.30
REWARD_SETTLE_SECONDS = 0.55
SCREENSHOTS = {"quantity_screenshot_id": "开箱数量", "screenshot_id": "开箱奖励"}


def data_dir():
    configured = os.environ.get("APEX_PACK_DATA_DIR")
    if configured:
        return Path(configured)
    return Path(os.environ.get("LOCALAPPDATA", Path.home())) / "ApexPackLedger"


def singleton():
    return acquire_instance("Local\\ApexPackLedger")


def timestamp(seconds):
    millis = round(seconds * 1000)
    return f"{millis // 60000:02d}:{millis % 60000 / 1000:06.3f}"


class Desktop:
    def __init__(self, root, *, panel=None, folder=None, on_change=None, total_var=None):
        self.root = root
        self.panel = panel
        self.on_change = on_change
        self.capture_handle = None
        self.folder = Path(folder) if folder else data_dir()
        self.db = Ledger(self.folder / "history.sqlite3")
        self.receipts = PackReceipts(self.folder / "history.sqlite3")
        self.log = logging.Logger("pack-capture")
        self.closing = False
        self.events = Queue()
        self.stop = Event()
        self.mode = None
        self.worker = None
        self.counter = None
        self.target = None
        self.status = tk.StringVar(value="自动记录已关闭。")
        self.live_enabled = tk.BooleanVar(value=False)
        self.monitor_state = tk.StringVar(value="暂停")
        self.baseline = tk.StringVar()
        self.total = total_var if total_var is not None else tk.StringVar(value="0")
        self.pending = tk.StringVar(value="0")
        self._build()
        self.refresh()
        self.timer = root.after(70, self.poll)
        if panel is None:
            root.protocol("WM_DELETE_WINDOW", self.close)
        if panel is None or not (self.folder / "capture-paused").exists():
            self.start("live", self.live)

    def _build(self):
        root = self.root
        if self.panel is not None:
            self._build_body(self.panel, root.winfo_fpixels("1i") / 96)
            return
        root.title(TITLE)
        set_window_icon(root)
        scale = root.winfo_fpixels("1i") / 96
        width = min(round(970 * scale), root.winfo_screenwidth() - 32)
        height = min(round(680 * scale), root.winfo_screenheight() - 90)
        root.geometry(f"{width}x{height}")
        root.minsize(min(round(730 * scale), width), min(round(520 * scale), height))
        root.configure(background=BACKGROUND)
        configure_style(root)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(0, weight=1)

        sidebar = tk.Frame(root, width=round(165 * scale), background=SIDEBAR)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.pack_propagate(False)
        tk.Frame(sidebar, background=LINE).place(relx=1, relheight=1, width=1, anchor="ne")
        self.logo = site_brand(round(128 * scale))
        tk.Label(sidebar, image=self.logo, background=SIDEBAR, borderwidth=0).pack(
            anchor="w", padx=round(18 * scale), pady=(round(25 * scale), round(28 * scale)))
        ttk.Button(sidebar, text="开箱记录", style="Active.Nav.TButton",
                   command=lambda: self.table.focus_set()).pack(fill="x", padx=13)
        update_button(sidebar, "ApexPackLedger", self.close, lambda: self.mode == "replay")
        ttk.Button(sidebar, text="本地存档", style="Nav.TButton",
                   command=lambda: os.startfile(self.folder)).pack(side="bottom", fill="x", padx=13, pady=14)

        tk.Frame(sidebar, height=1, background=LINE).pack(side="bottom", fill="x", padx=20, pady=4)
        monitor_indicator(sidebar, "开箱识别", self.monitor_state, lambda: self.live_button.focus_set())
        body = ttk.Frame(root, padding=(18, 10))
        body.grid(row=0, column=1, sticky="nsew")
        self._build_body(body, scale)

    def _build_body(self, body, scale):
        body.columnconfigure(0, weight=1)
        body.rowconfigure(3, weight=1)
        header = ttk.Frame(body)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.live_button = ttk.Checkbutton(header, text="  本机开箱自动识别", variable=self.live_enabled,
                                           style="Toolbar.Switch.TCheckbutton", command=self.toggle)
        self.live_button.pack(side="left")
        self.replay_button = ttk.Button(header, text="离线回放", style="Toolbar.TButton", command=self.select_video)
        self.replay_button.pack(side="right")

        facts = ttk.Frame(body)
        facts.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        for col, (caption, amount, color, symbol, tile) in enumerate((
                ("已开箱数量", self.total, ACCENT, "pack", BLUE_TILE),
                ("待确认批次", self.pending, WARN, "records", PINK_TILE))):
            facts.columnconfigure(col, weight=1, uniform="metrics")
            card = Card(facts, height=round(64 * scale), padding=round(7 * scale))
            card.grid(row=0, column=col, sticky="ew", padx=(0, 9) if col == 0 else 0)
            image = icon_image(card.body, symbol, color, size=round(22 * scale), fill=tile)
            icon = surface_label(card.body, image=image)
            icon.image = image
            icon.pack(side="right")
            surface_label(card.body, caption, color=MUTED, size=9).pack(anchor="w")
            value = surface_label(card.body, textvariable=amount, color=INK if col == 0 else color)
            value.configure(font=(NUMBERS, 21, "bold"))
            value.pack(anchor="w")

        status = ttk.Label(body, textvariable=self.status, style="Status.TLabel", anchor="w", justify="left")
        status.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        status.bind("<Configure>", lambda event: status.configure(wraplength=max(100, event.width - 20)))

        card = Card(body, height=1, padding=6)
        card.grid(row=3, column=0, sticky="nsew")
        card.body.columnconfigure(0, weight=1)
        card.body.rowconfigure(1, weight=1)
        heading = tk.Frame(card.body, background=PAPER)
        heading.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        surface_label(heading, "批次记录", size=10, bold=True).pack(side="left")
        surface_label(heading, textvariable=self.baseline, color=MUTED, size=8).pack(side="right")
        self.table = self.make_table(card.body, ("时间", "数量", "类型", "记录依据", "截图"),
                                     (144, 55, 100, 190, 95), row=1)
        self.table.bind("<<TreeviewSelect>>", lambda _event: self.selection())
        self.empty = surface_label(card.body, "尚无开箱记录", color=MUTED)
        actions = ttk.Frame(body)
        actions.grid(row=4, column=0, sticky="ew", pady=(5, 0))
        self.image_buttons = {}
        for field, label in SCREENSHOTS.items():
            button = ttk.Button(actions, text=label + "图", command=lambda key=field: self.open_receipt(key))
            button.pack(side="left", padx=(0, 6))
            self.image_buttons[field] = button
        if self.panel is None:
            ttk.Button(actions, text="手动补记", command=self.manual).pack(side="left")
        self.dismiss_button = ttk.Button(actions, text="忽略待补", command=self.dismiss)
        self.dismiss_button.pack(side="right")
        self.confirm_button = ttk.Button(actions, text="补填数量", command=self.confirm)
        self.confirm_button.pack(side="right", padx=(0, 8))

    @staticmethod
    def make_table(parent, columns, widths, *, row):
        table = ttk.Treeview(parent, columns=columns, show="headings", selectmode="browse", height=4)
        scale = table.winfo_fpixels("1i") / 96
        for column, width in zip(columns, widths):
            table.heading(column, text=column, anchor="w")
            table.column(column, width=round(width * scale), minwidth=round(width * scale * .75), anchor="w")
        table.tag_configure("alternate", background=STRIPE)
        table.tag_configure("pending", foreground=WARN)
        table.grid(row=row, column=0, sticky="nsew")
        table_scrollbars(table, parent, row)
        return table

    def refresh(self):
        rows = self.db.list()
        self.rows = {str(row["id"]): row for row in rows}
        if self.on_change is None:
            self.total.set(f"{sum(row['quantity'] or 0 for row in rows):,}")
        self.pending.set(f"{sum(row['quantity'] is None for row in rows):,}")
        baseline = self.db.reset_baseline()
        self.baseline.set(f"已设置重置基线 · {baseline:,} 个" if baseline is not None else "")
        selected = self.table.selection()
        self.table.delete(*self.table.get_children())
        for index, (entry_id, row) in enumerate(self.rows.items()):
            values = (row["created_at"][:19].replace("T", " "), row["quantity"] or "待补",
                      row["pack_type"], row["reason"], " / ".join(label[2:] for field, label in SCREENSHOTS.items()
                                                                  if row[field]) or "无截图")
            tags = ("alternate",) if index % 2 else ()
            if row["quantity"] is None:
                tags += ("pending",)
            self.table.insert("", "end", iid=entry_id, values=values, tags=tags)
        if rows:
            self.empty.place_forget()
        else:
            self.empty.place(relx=.52, rely=.53, anchor="center")
        if selected and selected[0] in self.rows:
            self.table.selection_set(selected[0])
        self.selection()
        if self.on_change:
            self.on_change()

    def selected(self):
        selection = self.table.selection()
        return self.rows.get(selection[0]) if selection else None

    def selection(self):
        row = self.selected()
        state = "normal" if row is not None and row["quantity"] is None else "disabled"
        self.confirm_button.configure(state=state)
        self.dismiss_button.configure(state=state)
        for field, button in self.image_buttons.items():
            button.configure(state="normal" if row and row[field] else "disabled")

    def open_receipt(self, field):
        row = self.selected()
        if row and row[field]:
            self.receipts.show(self.root, row[field], SCREENSHOTS[field])

    def ask_quantity(self):
        return simpledialog.askinteger("补记数量", "这一笔实际已开启多少个组合包？",
                                       parent=self.root, minvalue=1, maxvalue=1_000_000)

    def manual(self):
        amount = self.ask_quantity()
        if amount is not None:
            self.store(lambda: self.db.add(amount, "未识别类型", "手动补记"))

    def confirm(self):
        row = self.selected()
        if row is not None and row["quantity"] is None:
            amount = self.ask_quantity()
            if amount is not None:
                self.store(lambda: self.db.confirm(row["id"], amount))

    def dismiss(self):
        row = self.selected()
        if row is not None and row["quantity"] is None and messagebox.askyesno(
                "忽略待补", "移除这笔待补记录？", parent=self.root):
            self.store(lambda: self.db.dismiss(row["id"]))

    def store(self, operation):
        try:
            operation()
        except sqlite3.Error as exc:
            self.log.error("本地保存失败 %s", exc)
            self.status.set(f"本地保存失败，请检查存档目录。{exc}")
            return False
        self.refresh()
        return True

    def toggle(self):
        enabled = self.live_enabled.get()
        if self.panel is not None:
            try:
                paused = self.folder / "capture-paused"
                if enabled:
                    paused.unlink(missing_ok=True)
                else:
                    paused.touch()
            except OSError as exc:
                self.live_enabled.set(self.mode == "live")
                self.status.set(f"本次设置未能保存 · {exc}")
                return
        if enabled:
            self.start("live", self.live)
        elif self.mode == "live":
            self.stop.set()
            self.live_button.configure(state="disabled")
            self.status.set("正在暂停自动记录…")

    def select_video(self):
        if self.mode == "replay":
            self.stop.set()
            self.replay_button.configure(state="disabled")
            self.status.set("正在停止回放…")
            return
        paths = filedialog.askopenfilenames(parent=self.root, title="选择回放用的视频",
                                            filetypes=[("视频", "*.mp4 *.mov *.mkv *.avi *.webm")])
        if paths:
            self.start("replay", lambda: self.replay(paths))

    def start(self, mode, operation):
        if self.mode is not None or self.closing:
            return
        if mode == "live":
            if self.panel is not None:
                try:
                    self.capture_handle = singleton()
                except OSError as exc:
                    self.live_enabled.set(False)
                    self.monitor_state.set("失败")
                    self.status.set(f"无法启动开箱识别 · {exc}")
                    return
                if self.capture_handle is None:
                    self.live_enabled.set(False)
                    self.monitor_state.set("被占用")
                    self.status.set("独立开箱计数器正在记录。关闭后可在这里开启自动记录。")
                    return
            if not self.log.handlers:
                handler = RotatingFileHandler(self.folder / "capture.log", maxBytes=256_000,
                                              backupCount=1, encoding="utf-8", delay=True)
                handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
                self.log.addHandler(handler)
        self.last_error = None
        self.live_save_failed = False
        self.mode = mode
        self.stop.clear()
        self.status.set("等待 Apex 进入前台…" if mode == "live" else "正在读取回放…")
        self.live_enabled.set(mode == "live")
        self.monitor_state.set("等待" if mode == "live" else "回放")
        self.live_button.configure(state="normal" if mode == "live" else "disabled")
        self.replay_button.configure(text="停止回放" if mode == "replay" else "离线回放",
                                     state="normal" if mode == "replay" else "disabled")

        def run():
            try:
                operation()
            except Exception as exc:
                self.events.put(("error", str(exc) or "处理失败。"))
            finally:
                self.events.put(("done", mode))

        self.worker = Thread(target=run, daemon=True, name=f"pack-{mode}")
        self.worker.start()

    def live(self):
        from pack_tracker.counter import Counter
        from pack_tracker.vision import PackScreenDetector
        from pack_tracker.replay import SAMPLE_INTERVAL
        import cv2
        import numpy as np

        cv2.setNumThreads(1)
        detector = PackScreenDetector()
        if self.counter is None:
            self.counter = Counter()
        self.counter.interrupt()
        last_status = None
        active = False
        pending = quantity_frame = reward_frame = None

        def save_pending():
            nonlocal pending, quantity_frame, reward_frame
            if pending is not None:
                self.events.put(("entry", (pending, self.encode_receipt(reward_frame),
                                            self.encode_receipt(quantity_frame))))
                pending = quantity_frame = reward_frame = None

        try:
            while not self.stop.is_set():
                started = monotonic()
                hwnd = foreground_apex_window(allow_title=True)
                screen = None
                blank = False
                if hwnd:
                    try:
                        image = grab_client(hwnd)
                    except (OSError, ValueError):
                        image = None
                    if image is not None and foreground_apex_window(allow_title=True) == hwnd:
                        blank = image.resize((64, 36)).convert("L").getextrema()[1] <= 16
                        captured_at = monotonic()
                        screen = detector.read(cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR))

                if pending is not None:
                    same_page = screen is not None and hwnd == self.target and screen.page == pending.kind
                    if same_page:
                        reward_frame = image
                    if not same_page or captured_at - pending.at >= REWARD_SETTLE_SECONDS:
                        save_pending()

                interval = PROBE_INTERVAL
                if screen is None:
                    if active:
                        self.counter.interrupt()
                    active = False
                    status = "等待 Apex 进入前台…" if hwnd is None else "等待可读取的游戏画面…"
                else:
                    active = True
                    if self.target != hwnd:
                        self.target = hwnd
                        self.counter = Counter()
                    if screen.page != "other" or self.counter.chooser or self.counter.transition is not None:
                        interval = SAMPLE_INTERVAL
                    entry = self.counter.observe(screen, captured_at, image)
                    if screen.page == "chooser":
                        status = f"开箱页 · 已读 {screen.quantity} 个" if screen.quantity else "开箱页 · 等待数量清晰"
                    elif screen.page in ("single", "batch"):
                        status = "已识别奖励画面。"
                    else:
                        status = "抓到黑屏；持续黑屏时请切换到无边框窗口。" if blank else "已抓到游戏画面，等待开箱页。"
                    status = f"{image.width}×{image.height} · {status}"
                    if entry is not None:
                        pending = entry
                        quantity_frame = self.counter.quantity_frame
                        self.counter.quantity_frame = None
                        reward_frame = image
                if status != last_status:
                    self.log.info(status)
                    self.events.put(("live_status", ("运行" if active else "等待", status)))
                    last_status = status
                self.stop.wait(max(0, interval - (monotonic() - started)))
        finally:
            save_pending()
            self.counter.quantity_frame = None

    def encode_receipt(self, image):
        if image is not None:
            try:
                return compressed(image)
            except (OSError, ValueError) as exc:
                self.log.warning("开箱截图压缩失败 %s", exc)
        return None

    def replay(self, paths):
        from pack_tracker.replay import run_replay
        results = []
        for i, path in enumerate(paths, 1):
            if self.stop.is_set():
                return
            name = Path(path).name
            entries = run_replay(path, stopped=self.stop.is_set, progress=lambda progress:
                                 self.events.put(("status", f"回放 {i}/{len(paths)} · {name} · {progress:.0%}")))
            results.append((name, entries))
        if not self.stop.is_set():
            self.events.put(("replayed", results))

    def display_replay(self, results):
        window = tk.Toplevel(self.root, background=BACKGROUND)
        window.title("离线回放结果")
        window.transient(self.root)
        scale = window.winfo_fpixels("1i") / 96
        width = min(round(820 * scale), window.winfo_screenwidth() - 32)
        height = min(round(390 * scale), window.winfo_screenheight() - 90)
        window.geometry(f"{width}x{height}")
        pane = ttk.Frame(window, padding=15)
        pane.pack(fill="both", expand=True)
        pane.columnconfigure(0, weight=1)
        pane.rowconfigure(1, weight=1)
        entries = [entry for _, batches in results for entry in batches]
        total = sum(entry.quantity or 0 for entry in entries)
        pending = sum(entry.quantity is None for entry in entries)
        ttk.Label(pane, text=f"回放计数 {total} 个 · {len(entries)} 批 · {pending} 批待补",
                  font=(FONT, 13, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 11))
        table = self.make_table(pane, ("视频", "结果时间", "数量", "类型", "识别说明"),
                                (215, 75, 60, 100, 175), row=1)
        row_index = 0
        for name, batches in results:
            for entry in batches:
                tags = ("alternate",) if row_index % 2 else ()
                if entry.quantity is None:
                    tags += ("pending",)
                table.insert("", "end", values=(name, timestamp(entry.at), entry.quantity or "待补",
                                               entry.pack_type, entry.reason), tags=tags)
                row_index += 1
        ttk.Button(pane, text="关闭", command=window.destroy).grid(row=3, column=0, sticky="e", pady=(9, 0))

    def drain_events(self):
        try:
            while True:
                kind, value = self.events.get_nowait()
                if kind == "status":
                    self.status.set(value)
                elif kind == "live_status":
                    state, message = value
                    if not self.stop.is_set() and not self.live_save_failed:
                        self.monitor_state.set(state)
                        self.status.set(message)
                elif kind == "entry":
                    record, reward, quantity = value
                    self.live_save_failed = not self.store(
                        lambda: self.db.add(record.quantity, record.pack_type, record.reason, reward, quantity))
                    if self.live_save_failed:
                        self.monitor_state.set("失败")
                    else:
                        self.monitor_state.set("运行")
                        self.receipts.wake.set()
                        message = f"已自动登记 {record.quantity} 个。" if record.quantity else "识别到一批，数量待补。"
                        self.log.info("已写入本地账本 数量=%s 类型=%s %s", record.quantity, record.pack_type, record.reason)
                        self.status.set(message)
                elif kind == "replayed":
                    if not self.closing:
                        self.display_replay(value)
                elif kind == "error":
                    self.log.error(value)
                    self.status.set(value)
                    if not self.closing and self.panel is None:
                        messagebox.showerror(TITLE, value, parent=self.root)
                    self.last_error = value
                    self.monitor_state.set("失败")
                elif kind == "done":
                    self.mode = None
                    for handler in self.log.handlers[:]:
                        self.log.removeHandler(handler)
                        handler.close()
                    if self.capture_handle is not None:
                        release_instance(self.capture_handle)
                        self.capture_handle = None
                    self.live_enabled.set(False)
                    self.live_button.configure(state="normal")
                    self.monitor_state.set("失败" if self.last_error else "暂停")
                    self.replay_button.configure(text="离线回放", state="normal")
                    self.status.set(self.last_error or ("自动记录已关闭。" if value == "live" else "已退出回放模式。"))
        except Empty:
            pass

    def poll(self):
        self.drain_events()
        if self.closing and self.panel is None and self.mode is None:
            self.close()
            return
        self.timer = self.root.after(70, self.poll)

    def close(self):
        self.closing = True
        self.stop.set()
        if self.worker is not None:
            self.worker.join(timeout=0.075)
            if self.worker.is_alive():
                return False
        self.drain_events()
        self.root.after_cancel(self.timer)
        self.receipts.close()
        self.db.close()
        for handler in self.log.handlers:
            handler.close()
        if self.panel is None:
            self.root.destroy()
        return True


def main():
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument("--replay", nargs="+", help="用同一套识别规则回放视频并输出批次")
    parser.add_argument("--output", type=Path, help="保存回放结果 JSON")
    args = parser.parse_args()
    if args.replay:
        import cv2
        from pack_tracker.replay import run_replay
        cv2.setNumThreads(1)
        result = json.dumps([{"file": Path(path).name, "batches": [asdict(event) for event in run_replay(path)]}
                             for path in args.replay], ensure_ascii=False, indent=2)
        if args.output:
            args.output.write_text(result + "\n", encoding="utf-8")
        else:
            print(result)
        return
    enable_dpi_awareness()
    handle = singleton()
    if handle is None:
        messagebox.showinfo(TITLE, "开箱计数器已经打开。")
        return
    try:
        root = tk.Tk()
        Desktop(root)
        root.mainloop()
    finally:
        release_instance(handle)


if __name__ == "__main__":
    main()
