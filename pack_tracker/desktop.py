"""Local Windows app for passive batch counting and offline replay."""
import argparse
import json
import logging
from collections import Counter as TypeCounts
from logging.handlers import RotatingFileHandler
import os
import sqlite3
import tkinter as tk
from dataclasses import asdict
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from time import monotonic
from tkinter import filedialog, font, messagebox, simpledialog, ttk

from PIL import ImageTk

import sys

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from appearance import (
    ACCENT, BACKGROUND, BLUE, BLUE_TILE, FONT, INK, LINE, MUTED, NUMBERS, PAPER, PINK, PINK_TILE,
    PURPLE, SIDEBAR, SOFT, STRIPE, WARN, Card, FlowFrame, configure_style, icon_image, monitor_indicator,
    rounded_image, set_window_icon, site_brand, surface_label, table_scrollbars,
)
from capture import acquire_instance, enable_dpi_awareness, foreground_apex_window, grab_client, release_instance
from pack_tracker.ledger import Ledger, SPARK_TYPES, UNKNOWN, normalize_pack_type
from pack_tracker.standalone_services import LocalPackReceipts, standalone_update_button

TITLE = "Apex 开箱计数器"
SCREENSHOTS = {"quantity_screenshot_id": "开箱数量", "screenshot_id": "开箱奖励"}
SPARK_GOLD = "#E5B94A"
TYPE_COLORS = dict(zip(SPARK_TYPES, (BLUE, PURPLE, SPARK_GOLD)))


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


class Pill(tk.Canvas):
    def __init__(self, parent, name, count, color, scale):
        super().__init__(parent, background=PAPER, highlightthickness=0)
        self.inset = round(10 * scale)
        self.dot_size = max(3, round(6 * scale))
        self.line_padding = round(4 * scale)
        text_font = font.Font(root=self, font=(FONT, 9))
        count_font = font.Font(root=self, font=(NUMBERS, 11, "bold"))
        count_text = f"{count:,}"
        self.label_left = 2 * self.inset + self.dot_size
        self.count_width = count_font.measure(count_text)
        self.text_space = self.label_left + self.count_width + 2 * self.inset + 2
        self.preferred_width = self.text_space + text_font.measure(name)
        self.backdrop = self.create_image(0, 0, anchor="nw")
        self.dot = self.create_oval(0, 0, 0, 0, fill=color, outline="")
        self.label = self.create_text(0, 0, anchor="w", text=name, font=text_font, fill=INK)
        self.count = self.create_text(0, 0, anchor="e", text=count_text, font=count_font, fill=color)
        self.fonts = text_font, count_font
        self.fit(self.preferred_width)
        self.bind("<Configure>", self.redraw)

    def fit(self, available_width):
        width = min(self.preferred_width, available_width)
        self.itemconfigure(self.label, width=max(1, width - self.text_space))
        _, top, _, bottom = self.bbox(self.label)
        height = max(bottom - top, self.fonts[1].metrics("linespace")) + 2 * self.line_padding
        if (width, height) != (int(self.cget("width")), int(self.cget("height"))):
            self.configure(width=width, height=height)

    def redraw(self, event):
        width, height = event.width, event.height
        middle = height // 2
        radius = min(height // 2, 13)
        self.bitmap = ImageTk.PhotoImage(rounded_image(width, height, radius, SOFT, LINE), master=self)
        self.itemconfigure(self.backdrop, image=self.bitmap)
        top = middle - self.dot_size // 2
        self.coords(self.dot, self.inset, top, self.inset + self.dot_size, top + self.dot_size)
        self.coords(self.label, self.label_left, middle)
        self.coords(self.count, width - self.inset, middle)


class PackTypeFlow(FlowFrame):
    """Wrap long labels before the flow measures each row."""

    def __init__(self, parent, gap, on_reflow):
        self.on_reflow = on_reflow
        super().__init__(parent, gap, background=PAPER)

    def reflow(self, _event=None):
        width = self.winfo_width()
        if width <= 1:
            return
        for pill in self.items:
            pill.fit(width)
        super().reflow()
        self.on_reflow()


class Desktop:
    def __init__(self, root, *, panel=None, folder=None, on_change=None, total_var=None):
        self.root = root
        self.panel = panel
        self.on_change = on_change
        self.capture_handle = None
        self.folder = Path(folder) if folder else data_dir()
        self.db = Ledger(self.folder / "history.sqlite3")
        if panel is not None:
            from pack_receipts import PackReceipts

            self.receipts = PackReceipts(self.folder / "history.sqlite3")
        else:
            self.receipts = LocalPackReceipts(self.folder / "history.sqlite3")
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
        self.spark_total = tk.StringVar(master=root, value="0")
        self.pending = tk.StringVar(value="0")
        self.shown_type_counts = ()
        self.compact = False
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
        standalone_update_button(sidebar, "ApexPackLedger", self.close, lambda: self.mode == "replay")
        ttk.Button(sidebar, text="本地存档", style="Nav.TButton",
                   command=lambda: os.startfile(self.folder)).pack(side="bottom", fill="x", padx=13, pady=14)

        tk.Frame(sidebar, height=1, background=LINE).pack(side="bottom", fill="x", padx=20, pady=4)
        monitor_indicator(sidebar, "开箱识别", self.monitor_state, lambda: self.live_button.focus_set())
        body = ttk.Frame(root, padding=(18, 10))
        body.grid(row=0, column=1, sticky="nsew")
        self._build_body(body, scale)

    def _build_body(self, body, scale):
        body.columnconfigure(0, weight=1)
        body.rowconfigure(4, weight=1)
        header = ttk.Frame(body)
        header.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        self.live_button = ttk.Checkbutton(header, text="  本机开箱自动识别", variable=self.live_enabled,
                                           style="Toolbar.Switch.TCheckbutton", command=self.toggle)
        self.live_button.pack(side="left")
        self.replay_button = ttk.Button(header, text="离线回放", style="Toolbar.TButton", command=self.select_video)
        self.replay_button.pack(side="right")

        facts = ttk.Frame(body)
        facts.grid(row=1, column=0, sticky="ew", pady=(0, 6))
        self.fact_cards = []
        for spacer in (1, 3):
            facts.columnconfigure(spacer, minsize=round(9 * scale))
        for col, (caption, amount, color, symbol, tile) in enumerate((
                ("已开箱数量", self.total, ACCENT, "pack", BLUE_TILE),
                ("火花计数器", self.spark_total, SPARK_GOLD, "bolt", "#322A1C"),
                ("待确认批次", self.pending, WARN, "records", PINK_TILE))):
            facts.columnconfigure(2 * col, weight=1, uniform="metrics")
            card = Card(facts, height=round(64 * scale), padding=round(7 * scale))
            card.grid(row=0, column=2 * col, sticky="ew")
            image = icon_image(card.body, symbol, color, size=round(22 * scale), fill=tile)
            icon = surface_label(card.body, image=image)
            icon.image = image
            label = surface_label(card.body, caption, color=MUTED, size=9)
            value = surface_label(card.body, textvariable=amount, color=INK if col == 0 else color)
            value.configure(font=(NUMBERS, 21, "bold"))
            card.body.columnconfigure(0, weight=1)
            card.body.rowconfigure((0, 1), weight=1)
            label.grid(row=0, column=0, sticky="sw")
            value.grid(row=1, column=0, sticky="nw")
            icon.grid(row=0, column=1, rowspan=2, sticky="e")
            self.fact_cards.append((card, label, value, icon))

        status = ttk.Label(body, textvariable=self.status, style="Status.TLabel", anchor="w", justify="left")
        status.grid(row=2, column=0, sticky="ew", pady=(0, 6))
        status.bind("<Configure>", lambda event: status.configure(wraplength=max(100, event.width - 20)))

        self.type_scale = scale
        self.type_gap = round(6 * scale)
        self.type_card = Card(body, height=1, padding=round(8 * scale))
        self.type_card.grid(row=3, column=0, sticky="ew", pady=(0, 6))
        self.type_heading = surface_label(self.type_card.body, "箱型分类统计", size=10, bold=True)
        self.type_heading.pack(anchor="w", pady=(0, self.type_gap))
        self.type_viewport = tk.Frame(self.type_card.body, background=PAPER)
        self.type_viewport.pack(fill="x")
        self.type_viewport.columnconfigure(0, weight=1)
        self.type_view = tk.Canvas(self.type_viewport, width=1, height=1, background=PAPER,
                                   highlightthickness=0, yscrollincrement=max(1, round(12 * scale)))
        self.type_view.grid(row=0, column=0, sticky="ew")
        self.type_scroll = ttk.Scrollbar(self.type_viewport, orient="vertical", command=self.type_view.yview)
        self.type_view.configure(yscrollcommand=self.type_scroll.set)
        self.type_flow = PackTypeFlow(self.type_view, self.type_gap, self.resize_type_card)
        self.type_window = self.type_view.create_window(0, 0, window=self.type_flow, anchor="nw")
        self.type_view.bind("<Configure>", lambda event: self.type_view.itemconfigure(
            self.type_window, width=event.width))
        self.type_view.bind("<MouseWheel>", self.scroll_types)
        self.type_flow.bind("<MouseWheel>", self.scroll_types)
        self.resize_type_card()

        card = Card(body, height=1, padding=6)
        card.grid(row=4, column=0, sticky="nsew")
        card.body.columnconfigure(0, weight=1)
        card.body.rowconfigure(1, weight=1)
        heading = tk.Frame(card.body, background=PAPER)
        heading.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 3))
        surface_label(heading, "批次记录", size=10, bold=True).pack(side="left")
        surface_label(heading, textvariable=self.baseline, color=MUTED, size=8).pack(side="right")
        self.table = self.make_table(card.body, ("时间", "数量", "类型", "记录依据", "截图"),
                                     (132, 52, 165, 155, 80), row=1)
        self.table.bind("<<TreeviewSelect>>", lambda _event: self.selection())
        self.empty = surface_label(card.body, "尚无开箱记录", color=MUTED)
        actions = ttk.Frame(body)
        actions.grid(row=5, column=0, sticky="ew", pady=(5, 0))
        self.image_buttons = {}
        action_style = "Filter.TButton" if self.panel is None else "TButton"
        for field, label in SCREENSHOTS.items():
            button = ttk.Button(actions, text=label + "图", style=action_style,
                                command=lambda key=field: self.open_receipt(key))
            button.pack(side="left", padx=(0, 6))
            self.image_buttons[field] = button
        if self.panel is None:
            ttk.Button(actions, text="手动补记", style=action_style, command=self.manual).pack(side="left")
            self.edit_button = ttk.Button(actions, text="修改记录", style=action_style, command=self.edit)
            self.edit_button.pack(side="left", padx=6)
            self.delete_button = ttk.Button(actions, text="删除记录", style=action_style, command=self.delete)
            self.delete_button.pack(side="left")
        self.dismiss_button = ttk.Button(actions, text="忽略待补", style=action_style, command=self.dismiss)
        self.dismiss_button.pack(side="right")
        self.confirm_button = ttk.Button(actions, text="补填数量", style=action_style, command=self.confirm)
        self.confirm_button.pack(side="right", padx=(0, 8))
        if self.panel is not None:
            body.bind("<Configure>", self.fit_body, add="+")

    def fit_body(self, event):
        compact = event.height < round(320 * self.type_scale)
        if compact == self.compact:
            return
        self.compact = compact
        for card, label, value, icon in self.fact_cards:
            card.configure(height=round((42 if compact else 64) * self.type_scale))
            card.body.rowconfigure(1, weight=0 if compact else 1)
            label.grid_configure(sticky="w" if compact else "sw")
            value.configure(font=(NUMBERS, 18 if compact else 21, "bold"))
            if compact:
                icon.grid_remove()
                value.grid_configure(row=0, column=1, sticky="e")
            else:
                value.grid_configure(row=1, column=0, sticky="nw")
                icon.grid()
        self.type_heading.pack_forget()
        self.type_viewport.pack_forget()
        if compact:
            self.type_heading.pack(side="left", padx=(0, self.type_gap))
            self.type_viewport.pack(side="left", fill="x", expand=True)
        else:
            self.type_heading.pack(anchor="w", pady=(0, self.type_gap))
            self.type_viewport.pack(fill="x")
        self.resize_type_card()

    def resize_type_card(self):
        heading = self.type_heading.winfo_reqheight()
        flow = self.type_flow.winfo_reqheight()
        visible = min(flow, round((36 if self.compact else 108) * self.type_scale))
        if int(self.type_view.cget("height")) != visible:
            self.type_view.configure(height=visible)
        self.type_view.configure(scrollregion=(0, 0, self.type_view.winfo_width(), flow))
        if visible < flow:
            self.type_scroll.grid(row=0, column=1, sticky="ns", padx=(self.type_gap, 0))
        else:
            self.type_scroll.grid_remove()
            self.type_view.yview_moveto(0)
        content = max(heading, visible) if self.compact else heading + self.type_gap + visible
        height = content + 2 * self.type_card.padding
        if int(self.type_card.cget("height")) != height:
            self.type_card.configure(height=height)

    def scroll_types(self, event):
        if self.type_scroll.winfo_ismapped() and event.delta:
            units = max(1, round(abs(event.delta) / 40))
            self.type_view.yview_scroll(-units if event.delta > 0 else units, "units")
            return "break"

    def refresh_type_counts(self):
        counts = {name: 0 for name in SPARK_TYPES}
        counts.update((row["pack_type"], row["count"]) for row in self.db.type_counts())
        items = tuple(counts.items())
        if items != self.shown_type_counts:
            self.shown_type_counts = items
            for pill in self.type_flow.items:
                pill.destroy()
            pills = [Pill(self.type_flow, name, count,
                          TYPE_COLORS.get(name, MUTED if name == UNKNOWN else PINK), self.type_scale)
                     for name, count in items]
            for pill in pills:
                pill.bind("<MouseWheel>", self.scroll_types)
            self.type_flow.arrange(*pills)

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
        self.spark_total.set(f"{self.db.spark_total():,}")
        self.refresh_type_counts()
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
        if self.panel is None:
            state = "normal" if row is not None else "disabled"
            self.edit_button.configure(state=state)
            self.delete_button.configure(state=state)
        for field, button in self.image_buttons.items():
            button.configure(state="normal" if row and row[field] else "disabled")

    def open_receipt(self, field):
        row = self.selected()
        if row and row[field]:
            self.receipts.show(self.root, row[field], SCREENSHOTS[field])

    def ask_quantity(self):
        return simpledialog.askinteger("补记数量", "这一笔实际已开启多少个组合包？",
                                       parent=self.root, minvalue=1, maxvalue=1_000_000)

    def ask_entry(self, title, quantity=None, pack_type=SPARK_TYPES[0]):
        window = tk.Toplevel(self.root, background=BACKGROUND)
        window.title(title)
        window.transient(self.root)
        window.resizable(False, False)
        pane = ttk.Frame(window, padding=16)
        pane.pack(fill="both", expand=True)
        amount_text = tk.StringVar(master=window, value="" if quantity is None else str(quantity))
        type_text = tk.StringVar(master=window, value=pack_type)
        hint = tk.StringVar(master=window)
        result = None

        ttk.Label(pane, text="数量（正整数）").grid(row=0, column=0, sticky="w", padx=(0, 12))
        amount = ttk.Entry(pane, textvariable=amount_text, width=26)
        amount.grid(row=0, column=1, sticky="ew")
        ttk.Label(pane, text="箱型").grid(row=1, column=0, sticky="w", pady=(8, 0))
        names = dict.fromkeys((*SPARK_TYPES, *(row["pack_type"] for row in self.rows.values()
                                               if row["pack_type"] != UNKNOWN)))
        ttk.Combobox(pane, textvariable=type_text, values=tuple(names), state="normal", width=24).grid(
            row=1, column=1, sticky="ew", pady=(8, 0))
        ttk.Label(pane, textvariable=hint, foreground=WARN).grid(row=2, column=0, columnspan=2, sticky="w")

        def submit(_event=None):
            nonlocal result
            try:
                value = int(amount_text.get())
            except ValueError:
                value = 0
            if not 1 <= value <= 1_000_000:
                hint.set("请输入 1 到 1,000,000 之间的正整数。")
                amount.focus_set()
                return
            name = type_text.get().strip()
            if not name:
                hint.set("请选择或输入箱型。")
                return
            result = value, name
            window.destroy()

        actions = ttk.Frame(pane)
        actions.grid(row=3, column=0, columnspan=2, sticky="e", pady=(8, 0))
        ttk.Button(actions, text="取消", command=window.destroy).pack(side="left", padx=(0, 8))
        ttk.Button(actions, text="保存", style="Primary.TButton", command=submit).pack(side="left")
        window.bind("<Return>", submit)
        window.bind("<Escape>", lambda _event: window.destroy())
        window.wait_visibility()
        window.grab_set()
        amount.focus_set()
        amount.selection_range(0, "end")
        window.wait_window()
        return result

    def manual(self):
        entry = self.ask_entry("手动补记")
        if entry is not None:
            self.store(lambda: self.db.add(*entry, "手动补记"))

    def edit(self):
        row = self.selected()
        if row is not None:
            entry = self.ask_entry("修改记录", row["quantity"], row["pack_type"])
            if entry is not None:
                self.store(lambda: self.db.update_entry(row["id"], *entry))

    def delete(self):
        row = self.selected()
        if row is not None and messagebox.askyesno("删除记录", "确定删除选中的批次记录？", parent=self.root):
            self.store(lambda: self.db.delete(row["id"]))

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
        from pack_tracker.replay import CaptureSession, PROBE_INTERVAL, encode_receipt
        import cv2
        import numpy as np

        cv2.setNumThreads(1)
        if self.counter is None:
            self.counter = Counter()
        self.counter.interrupt()
        last_status = None
        last_capture = None
        active = False

        def encode(image):
            try:
                return encode_receipt(image)
            except (OSError, ValueError) as exc:
                self.log.warning("开箱截图压缩失败 %s", exc)
                return None

        def save(entry, reward, quantity):
            self.events.put(("entry", (entry, encode(reward), encode(quantity))))

        session = CaptureSession(save, counter=self.counter, warm_up=False)

        try:
            while not self.stop.is_set():
                started = monotonic()
                hwnd = foreground_apex_window(allow_title=True)
                image = None
                if hwnd:
                    try:
                        image = grab_client(hwnd)
                    except (OSError, ValueError):
                        image = None
                    if image is not None and foreground_apex_window(allow_title=True) != hwnd:
                        image = None

                if image is None:
                    if active:
                        session.interrupt()
                    active = False
                    last_capture = None
                    status = "等待 Apex 进入前台…" if hwnd is None else "等待可读取的游戏画面…"
                else:
                    captured_at = monotonic()
                    active = True
                    if self.target != hwnd:
                        session.interrupt()
                        self.target = hwnd
                        self.counter = session.counter = Counter()
                        last_capture = None
                    frame = cv2.cvtColor(np.asarray(image.convert("RGB")), cv2.COLOR_RGB2BGR)
                    screen, _, elapsed = session.read(frame, captured_at, image)
                    if session.interval != PROBE_INTERVAL:
                        gap = "-" if last_capture is None else f"{(captured_at - last_capture) * 1000:.1f}"
                        self.log.info("采样 页面=%s 间隔毫秒=%s 识别毫秒=%.1f", screen.page, gap, elapsed)
                    last_capture = captured_at
                    if screen.page == "chooser":
                        status = f"开箱页 · 已读 {screen.quantity} 个" if screen.quantity else "开箱页 · 等待数量清晰"
                    elif screen.page in ("single", "batch"):
                        status = "已识别奖励画面。"
                    else:
                        blank = image.resize((64, 36)).convert("L").getextrema()[1] <= 16
                        status = "抓到黑屏；持续黑屏时请切换到无边框窗口。" if blank else "已抓到游戏画面，等待开箱页。"
                    status = f"{image.width}×{image.height} · {status}"
                if status != last_status:
                    self.log.info(status)
                    self.events.put(("live_status", ("运行" if active else "等待", status)))
                    last_status = status
                self.stop.wait(max(0, session.interval - (monotonic() - started)))
        finally:
            session.interrupt()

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
        pane.rowconfigure(2, weight=1)
        entries = [entry for _, batches in results for entry in batches]
        counts = TypeCounts()
        for entry in entries:
            if entry.quantity is not None:
                counts[normalize_pack_type(entry.pack_type)] += entry.quantity
        total = sum(counts.values())
        spark = sum(counts[name] for name in SPARK_TYPES)
        pending = sum(entry.quantity is None for entry in entries)
        ttk.Label(pane, text=f"总计 {total:,} 个 · 火花计数 {spark:,} · {len(entries):,} 批 · {pending:,} 批待补",
                  font=(FONT, 13, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 4))
        names = [name for name in SPARK_TYPES if name in counts]
        names.extend(sorted(counts.keys() - {*SPARK_TYPES, UNKNOWN}, key=lambda name: (-counts[name], name)))
        if UNKNOWN in counts:
            names.append(UNKNOWN)
        if names:
            detail = ttk.Label(pane, text=" · ".join(f"{name} {counts[name]:,}" for name in names), justify="left")
            detail.grid(row=1, column=0, sticky="ew", pady=(0, 7))
            detail.bind("<Configure>", lambda event: detail.configure(wraplength=event.width))
        table = self.make_table(pane, ("视频", "结果时间", "数量", "类型", "识别说明"),
                                (190, 72, 52, 155, 156), row=2)
        row_index = 0
        for name, batches in results:
            for entry in batches:
                tags = ("alternate",) if row_index % 2 else ()
                if entry.quantity is None:
                    tags += ("pending",)
                table.insert("", "end", values=(name, timestamp(entry.at), entry.quantity or "待补",
                                               entry.pack_type, entry.reason), tags=tags)
                row_index += 1
        ttk.Button(pane, text="关闭", command=window.destroy).grid(row=4, column=0, sticky="e", pady=(9, 0))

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
    parser.add_argument("--realtime", action="store_true", help="按单调时钟以原速采样 --replay 视频")
    parser.add_argument("--metrics", action="store_true", help="在回放报告中包含耗时和采样统计")
    parser.add_argument("--ledger-dir", type=Path, help="新建目录，为每段回放保存独立账本和双截图")
    parser.add_argument("--output", type=Path, help="保存回放结果 JSON")
    args = parser.parse_args()
    if not args.replay and (args.realtime or args.metrics or args.ledger_dir):
        parser.error("--realtime、--metrics 和 --ledger-dir 需要 --replay。")
    if args.replay:
        try:
            for stream in (sys.stdout, sys.stderr):
                reconfigure = getattr(stream, "reconfigure", None)
                if callable(reconfigure):
                    reconfigure(encoding="utf-8", errors="replace")
            replay_cli(args)
        except Exception as exc:
            if sys.stderr is not None:
                try:
                    print(f"回放失败：{exc}", file=sys.stderr)
                except (OSError, ValueError):
                    pass
            sys.exit(1)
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


def replay_cli(args):
    import cv2
    from pack_tracker.replay import encode_receipt, run_replay

    cv2.setNumThreads(1)
    if args.ledger_dir:
        args.ledger_dir.mkdir(parents=True)
    reports = []
    for index, path in enumerate(args.replay, 1):
        report = {"file": Path(path).name}
        metrics = {} if args.metrics or args.realtime else None
        ledger = None

        def save(entry, reward, quantity):
            ledger.add(entry.quantity, entry.pack_type, entry.reason,
                       encode_receipt(reward), encode_receipt(quantity))

        try:
            if args.ledger_dir:
                ledger_path = args.ledger_dir / str(index) / "history.sqlite3"
                ledger = Ledger(ledger_path)
                report["ledger"] = f"{index}/history.sqlite3"
            entries = run_replay(path, realtime=args.realtime, metrics=metrics,
                                 save=save if ledger else None)
            report["batches"] = [asdict(entry) for entry in entries]
            if ledger:
                for batch, row in zip(report["batches"], reversed(ledger.list()), strict=True):
                    batch.update(screenshot_id=row["screenshot_id"], quantity_screenshot_id=row["quantity_screenshot_id"])
            if metrics is not None:
                report["metrics"] = metrics
            reports.append(report)
        finally:
            if ledger:
                ledger.close()
        if args.output:
            args.output.write_text(json.dumps(reports, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not args.output and sys.stdout is not None:
        print(json.dumps(reports, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
