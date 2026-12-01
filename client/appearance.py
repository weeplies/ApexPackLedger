import tkinter as tk
from pathlib import Path
from tkinter import font, ttk

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageOps, ImageTk

ASSETS = Path(__file__).resolve().parent / "assets"
APP_ICON = ASSETS / "app-icon.ico"
BACKGROUND = "#0D0F13"
SIDEBAR = "#0A0C10"
PAPER = "#151820"
INSET = "#0E1117"
LINE = "#262C38"
ROW_LINE = "#222733"
INK = "#ECEEF2"
MUTED = "#9AA3B2"
ACCENT = "#FF5A5A"
ACCENT_HOVER = "#E04848"
PINK = "#F09CD0"
SOFT = "#1B1F29"
SELECTED = "#1E2432"
SELECTED_LINE = "#3B455B"
GOOD = "#7CE8B8"
BAD = "#FF8A8A"
WARN = "#F4D68A"

WHITE = "#FFFFFF"
BLUE = "#4C9AFF"
PURPLE = "#B07CFF"
BLUE_TILE = "#1B2838"
PINK_TILE = "#271E33"
STATUS = "#1A1F2B"
STRIPE = "#191D27"
ROW_HOVER = "#191E2A"
NEUTRAL_LINE = "#4A5160"
GAP_LINE = "#5C6678"
GAIN_AREA = "#163029"
LOSS_AREA = "#31181E"
PAUSED = "#6B7485"
DISABLED = "#232834"
FONT = "Microsoft YaHei UI"
NUMBERS = "Bahnschrift SemiCondensed"
MONITOR_COLORS = {"运行": GOOD, "暂停": PAUSED, "等待": WARN,
                  "失败": BAD, "被占用": WARN, "回放": BLUE}

TIER_COLORS = {
    "新手": MUTED, "菜鸟": MUTED, "青铜": "#C0834F", "白银": "#A9B4C2",
    "黄金": "#E5B94A", "白金": "#3FBFC4", "铂金": "#3FBFC4", "钻石": BLUE,
    "大师": PURPLE, "猎杀": ACCENT, "猎杀者": ACCENT, "顶尖猎杀者": ACCENT,
}


def placement_badge_colors(rank):
    """Return the badge fill, text color and optional outline."""
    if type(rank) is not int or rank < 1:
        return SOFT, MUTED, NEUTRAL_LINE
    if rank == 1:
        return ACCENT, "#2A0A0A", None
    if rank <= 3:
        return PURPLE, "#1E0B3A", None
    if rank <= 10:
        return BLUE, "#06172F", None
    return "#E6E9EE", BACKGROUND, None


def tier_color(rank_name):
    return TIER_COLORS.get(rank_name, MUTED) if isinstance(rank_name, str) else MUTED


def rounded_image(width, height, radius, fill, outline=None):
    factor = 2
    surface = Image.new("RGBA", (width * factor, height * factor))
    draw = ImageDraw.Draw(surface)
    draw.rounded_rectangle((0, 0, width * factor - 1, height * factor - 1),
                           radius * factor, fill, outline, width=factor)
    return surface.resize((width, height), Image.Resampling.LANCZOS)


class PlacementBadge:
    def __init__(self, master, scale, size):
        self.master = master
        self.font = font.Font(root=master, font=(NUMBERS, size, "bold"))
        self.width = max(round(36 * scale), self.font.measure("#99") + round(8 * scale))
        self.height = max(round(31 * scale), self.font.metrics("linespace") + round(4 * scale))
        self.radius = round(7 * scale)
        self.images = {}

    def content(self, rank):
        colors = placement_badge_colors(rank)
        fill, foreground, outline = colors
        if colors not in self.images:
            texture = rounded_image(self.width, self.height, self.radius, fill, outline)
            self.images[colors] = ImageTk.PhotoImage(texture, master=self.master)
        text = f"#{rank}" if type(rank) is int and rank > 0 else "—"
        return self.images[colors], text, foreground

    def update_label(self, label, rank):
        image, text, foreground = self.content(rank)
        label.configure(image=image, text=text, foreground=foreground)


def configure_style(root):
    theme = ttk.Style(root)
    theme.theme_use("clam")
    theme.configure(".", background=BACKGROUND, foreground=INK, bordercolor=LINE,
                    lightcolor=BACKGROUND, darkcolor=BACKGROUND, troughcolor=INSET,
                    selectbackground=SELECTED, selectforeground=WHITE)
    theme.map(".", background=[("disabled", BACKGROUND), ("active", SOFT)],
              foreground=[("disabled", PAUSED)], selectbackground=[("!focus", SELECTED)],
              selectforeground=[("!focus", WHITE)])
    theme.configure("TFrame", background=BACKGROUND)
    theme.configure("Surface.TFrame", background=PAPER)
    theme.configure("TLabel", background=BACKGROUND, foreground=INK, font=(FONT, 10))
    theme.configure("Surface.TLabel", background=PAPER, foreground=INK)
    theme.configure("Inset.TLabel", background=INSET, foreground=INK)
    theme.configure("Status.TLabel", background=STATUS, foreground=INK, font=(FONT, 9),
                    padding=(9, 4))
    theme.configure("TCheckbutton", background=PAPER, foreground=INK, font=(FONT, 10, "bold"),
                    padding=(0, 6))
    theme.map("TCheckbutton", background=[("active", PAPER)], foreground=[("disabled", MUTED)])
    scale = root.winfo_fpixels("1i") / 96
    switches = []
    for selected, disabled in ((False, False), (True, False), (False, True), (True, True)):
        track = DISABLED if disabled else ACCENT if selected else "#323A4A"
        texture = Image.new("RGBA", (160, 80))
        draw = ImageDraw.Draw(texture)
        draw.rounded_rectangle((0, 0, 159, 79), 39, fill=track)
        x = 88 if selected else 8
        draw.ellipse((x, 8, x + 63, 71), fill=PAUSED if disabled else WHITE)
        switches.append(ImageTk.PhotoImage(texture.resize((round(36 * scale), round(18 * scale)),
                                                           Image.Resampling.LANCZOS), master=root))
    root.switch_images = switches
    off, on, disabled_off, disabled_on = switches
    theme.element_create("CaptureSwitch.track", "image", off, ("disabled", "selected", disabled_on),
                         ("disabled", disabled_off), ("selected", on))
    theme.layout("Switch.TCheckbutton", [("Checkbutton.padding", {"children": [
        ("CaptureSwitch.track", {"side": "left", "sticky": ""}),
        ("Checkbutton.focus", {"side": "left", "children": [("Checkbutton.label", {"sticky": "w"})]})
    ]})])
    theme.configure("Toolbar.Switch.TCheckbutton", background=BACKGROUND)
    theme.map("Toolbar.Switch.TCheckbutton", background=[("active", BACKGROUND)])

    root.button_textures = []
    button_border = "#2F3747"
    nav_hover = "#12151B"
    styles = (
        ("TButton", SOFT, button_border, INK, SELECTED, 8, (13, 8)),
        ("Quiet.TButton", PAPER, PAPER, PINK, SOFT, 7, (10, 8)),
        ("Primary.TButton", ACCENT, ACCENT, WHITE, ACCENT_HOVER, 8, (14, 7)),
        ("Toolbar.TButton", SOFT, button_border, INK, SELECTED, 8, (12, 7)),
        ("Toolbar.Primary.TButton", ACCENT, ACCENT, WHITE, ACCENT_HOVER, 8, (14, 7)),
        ("Monitor.Nav.TButton", SIDEBAR, SIDEBAR, MUTED, nav_hover, 6, (7, 3)),
        ("Arrow.Nav.TButton", SIDEBAR, SIDEBAR, MUTED, nav_hover, 8, (7, 9)),
        ("Nav.TButton", SIDEBAR, SIDEBAR, MUTED, nav_hover, 8, (12, 9)),
        ("Active.Nav.TButton", SOFT, LINE, WHITE, SELECTED, 8, (12, 9)),
        ("Filter.TButton", INSET, LINE, MUTED, SOFT, 6, (5, 5)),
        ("Chosen.Filter.TButton", SOFT, "#3A4356", WHITE, SELECTED, 6, (5, 5)),
        ("Tab.TButton", INSET, LINE, MUTED, SOFT, 7, (8, 4)),
        ("Chosen.Tab.TButton", SELECTED, SELECTED_LINE, WHITE, SELECTED, 7, (8, 4)),
    )
    for name, fill, border, text, hover, radius, padding in styles:
        surrounding = (SIDEBAR if "Nav." in name else INSET if "Filter." in name
                       else BACKGROUND if name.startswith("Toolbar.") else PAPER)
        accent_nav = name == "Active.Nav.TButton"
        inset = max(1, round(2 * scale))
        stripe_width = max(1, round(3 * scale))
        extent = max(27, 2 * (inset + stripe_width) + 1)
        textures = []
        states = ((fill, border), (hover, hover if fill == ACCENT else border),
                  (fill, MUTED), (hover, MUTED), (DISABLED, LINE))
        for index, (color, edge) in enumerate(states):
            texture = rounded_image(extent, extent, radius, color, edge)
            if accent_nav and index < 4:
                ImageDraw.Draw(texture).rectangle(
                    (inset, radius, inset + stripe_width - 1, extent - radius - 1), fill=ACCENT)
            surface = Image.new("RGB", texture.size, surrounding)
            surface.paste(texture, mask=texture.getchannel("A"))
            textures.append(ImageTk.PhotoImage(surface, master=root))
        root.button_textures.extend(textures)
        element = name + ".Surface"
        normal, active, focused, focused_active, disabled = textures
        theme.element_create(element, "image", normal, ("disabled", disabled),
                             ("active", "focus", focused_active), ("active", active), ("focus", focused),
                             border=radius + 1, padding=0, sticky="nsew")
        theme.layout(name, [(element, {"sticky": "nsew", "children": [
            ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})
        ]})])
        theme.configure(name, padding=padding, foreground=text, font=(FONT, 9, "bold"),
                        background=surrounding, width=0)
        theme.map(name, foreground=[("disabled", PAUSED)])
    theme.configure("Nav.TButton", anchor="w")
    theme.configure("Monitor.Nav.TButton", anchor="w", font=(FONT, 8))
    theme.configure("Active.Nav.TButton", anchor="w")
    card = ImageTk.PhotoImage(rounded_image(27, 27, 9, PAPER, LINE), master=root)
    root.button_textures.append(card)
    theme.element_create("ContentCard.surface", "image", card, border=10, padding=0, sticky="nsew")
    theme.layout("ContentCard.TFrame", [("ContentCard.surface", {"sticky": "nsew", "children": [
        ("Frame.padding", {"sticky": "nsew"})
    ]})])
    theme.configure("ContentCard.TFrame", background=BACKGROUND)
    row_height = font.Font(root=root, font=(FONT, 10)).metrics("linespace") + max(7, round(6 * scale))
    theme.configure("Treeview", rowheight=row_height, background=PAPER, fieldbackground=PAPER, bordercolor=ROW_LINE,
                    foreground=INK, font=(FONT, 10), borderwidth=0, relief="flat")
    theme.configure("Treeview.Heading", background=SOFT, foreground=MUTED, relief="flat",
                    bordercolor=ROW_LINE, lightcolor=SOFT, darkcolor=SOFT,
                    borderwidth=0, padding=(6, 4), font=(FONT, 9, "bold"))
    theme.map("Treeview.Heading", background=[("active", SOFT)])
    theme.map("Treeview", background=[("selected", SELECTED)], foreground=[("selected", WHITE)])
    rail_width = max(9, round(10 * scale))
    rail_height = 2 * rail_width + 1
    trough_color = "#10141B"
    for orientation, size, sticky in (("Vertical", (rail_width, rail_height), "ns"),
                                      ("Horizontal", (rail_height, rail_width), "ew")):
        rail = ImageTk.PhotoImage(Image.new("RGB", size, trough_color), master=root)
        handles = []
        for color in ("#364054", "#53627D"):
            shape = rounded_image(*size, rail_width // 2, color)
            handle = Image.new("RGB", size, trough_color)
            handle.paste(shape, mask=shape.getchannel("A"))
            handles.append(ImageTk.PhotoImage(handle, master=root))
        handle, active = handles
        root.button_textures.extend((rail, handle, active))
        trough, thumb = (f"Apex.{orientation}.Scrollbar.{part}" for part in ("trough", "thumb"))
        theme.element_create(trough, "image", rail, border=rail_width // 2, sticky=sticky)
        theme.element_create(thumb, "image", handle, ("active", active), ("pressed", active),
                             border=rail_width // 2, sticky="nsew")
        style = f"{orientation}.TScrollbar"
        theme.configure(style, background=trough_color)
        theme.map(style, background=[("disabled", trough_color), ("active", trough_color)])
        theme.layout(style, [(trough, {"sticky": sticky, "children": [
            (thumb, {"expand": True, "sticky": "nsew"})
        ]})])
    for name in ("TEntry", "TCombobox"):
        theme.configure(name, fieldbackground=INSET, background=SOFT, foreground=INK,
                        insertcolor=INK, bordercolor=LINE, lightcolor=INSET, darkcolor=INSET,
                        selectbackground=SELECTED_LINE, selectforeground=WHITE, arrowcolor=MUTED,
                        padding=(8, 4))
        theme.map(name, fieldbackground=[("disabled", DISABLED), ("readonly", INSET)],
                  background=[("disabled", DISABLED), ("pressed", SELECTED), ("active", SELECTED)],
                  foreground=[("disabled", PAUSED)], arrowcolor=[("disabled", PAUSED), ("active", WHITE)],
                  bordercolor=[("focus", ACCENT), ("active", SELECTED_LINE)])
    theme.configure("Horizontal.TProgressbar", background=ACCENT, troughcolor=ROW_LINE,
                    bordercolor=ROW_LINE, lightcolor=ACCENT, darkcolor=ACCENT, thickness=9)

    for pattern, color in (
        ("*Toplevel.background", BACKGROUND), ("*Frame.background", BACKGROUND),
        ("*Label.background", BACKGROUND), ("*Label.foreground", INK),
        ("*Button.background", SOFT), ("*Button.foreground", INK),
        ("*Button.activeBackground", SELECTED), ("*Button.activeForeground", WHITE),
        ("*Entry.background", INSET), ("*Entry.foreground", INK), ("*Entry.insertBackground", INK),
        ("*Entry.selectBackground", SELECTED_LINE), ("*Entry.selectForeground", WHITE),
        ("*Entry.highlightBackground", LINE), ("*Entry.highlightColor", ACCENT),
        ("*TCombobox*Listbox*Background", INSET), ("*TCombobox*Listbox*Foreground", INK),
        ("*TCombobox*Listbox*selectBackground", SELECTED), ("*TCombobox*Listbox*selectForeground", WHITE),
    ):
        root.option_add(pattern, color)


class Card(tk.Canvas):
    def __init__(self, parent, height, padding=12, *, width=2, background=BACKGROUND):
        super().__init__(parent, width=width, height=height, highlightthickness=0, background=background)
        self.padding = padding
        self.surface = self.create_image(0, 0, anchor="nw")
        self.body = tk.Frame(self, background=PAPER)
        self.window = self.create_window(padding, padding, window=self.body, anchor="nw")
        self.bind("<Configure>", self.redraw)

    def redraw(self, event):
        if min(event.width, event.height) < 2:
            return
        self.bitmap = ImageTk.PhotoImage(rounded_image(event.width, event.height, 11, PAPER, LINE), master=self)
        self.itemconfigure(self.surface, image=self.bitmap)
        self.itemconfigure(self.window, width=max(1, event.width - 2 * self.padding),
                           height=max(1, event.height - 2 * self.padding))


class FlowFrame(tk.Frame):
    """Lay out control groups left to right and wrap them as a unit."""

    def __init__(self, parent, gap, *, background=BACKGROUND):
        super().__init__(parent, height=1, background=background)
        self.gap = gap
        self.items = ()
        self.bind("<Configure>", self.reflow)

    def arrange(self, *widgets, right=None):
        self.items = widgets
        self.right = right
        self.reflow()

    def reflow(self, _event=None):
        width = self.winfo_width()
        if width <= 1 or not self.items:
            return
        rows = [[]]
        used = 0
        for widget in self.items:
            size = widget.winfo_reqwidth()
            if rows[-1] and used + size > width:
                rows.append([])
                used = 0
            rows[-1].append(widget)
            used += size + self.gap
        top = 0
        for row in rows:
            height = max(widget.winfo_reqheight() for widget in row)
            left = 0
            for widget in row:
                size = min(width, widget.winfo_reqwidth())
                x = width - size if widget is self.right else left
                widget.place(x=x, y=top + (height - widget.winfo_reqheight()) // 2, width=size)
                left += size + self.gap
            top += height + self.gap
        height = top - self.gap
        if int(self.cget("height")) != height:
            self.configure(height=height)


class Banner(tk.Canvas):
    def __init__(self, parent, title, description, scale, height=174, *, art_fraction=1):
        super().__init__(parent, height=round(height * scale), highlightthickness=0, background=BACKGROUND)
        with Image.open(ASSETS / "arena-banner.webp") as source:
            self.art = source.convert("RGB")
        self.scale = scale
        self.preferred_height = height
        self.art_fraction = art_fraction
        self.backdrop = self.create_image(0, 0, anchor="nw")
        self.rule = self.create_oval(0, 0, 0, 0, fill=PINK, outline="")
        self.brand = self.create_text(0, 0, anchor="nw", text="APEX LEGENDS", fill="#F6BCE0",
                                      font=(NUMBERS, 10, "bold"))
        self.title = self.create_text(0, 0, anchor="nw", text=title, fill="#F5F8FC", font=(FONT, 24, "bold"))
        self.description = self.create_text(0, 0, anchor="nw", text=description, fill="#B4BECE", font=(FONT, 10))
        self.bind("<Configure>", self.redraw)

    def fit_window(self, height, reserve):
        space = height / self.scale - reserve
        target = round(min(self.preferred_height, max(64, space)) * self.scale)
        if int(self.cget("height")) != target:
            self.configure(height=target)

    def redraw(self, event):
        width, height = event.width, event.height
        if min(width, height) < 3:
            return
        scale = self.scale
        compact = height < 112 * scale or (self.art_fraction < 1 and width < 510 * scale)
        show_description = height >= 91 * scale
        inset = round((18 if compact else 28) * scale)
        title_y = (round(30 * scale) if compact
                   else max(round(32 * scale), (height - round(42 * scale)) // 2))
        brand_y = title_y - round((22 if compact else 26) * scale)

        artwork = Image.new("RGB", (width, height), "#10141E")
        art_width = max(1, round(width * self.art_fraction))
        fitted = ImageOps.contain(self.art, (art_width, height), Image.Resampling.LANCZOS)
        left = width - fitted.width
        top = (height - fitted.height) // 2
        artwork.paste(fitted, (left, top))

        # Soft wide fade from dark tactical canvas into the anime illustration
        blend = Image.new("L", (width, 1))
        fade = max(1, fitted.width * .46)
        blend.putdata([round(255 * (min(1, max(0, (x - left) / fade)) ** 1.35)) for x in range(width)])
        night, slate = ImageColor.getrgb("#10141E"), ImageColor.getrgb("#151B28")
        gradient = Image.new("RGB", (width, 1))
        gradient.putdata([
            tuple(round(start + (end - start) * min(1, x / max(1, left + fade))) for start, end in zip(night, slate))
            for x in range(width)
        ])
        alpha = blend.resize((width, height))
        if self.art_fraction < 1 and top > 2:
            edge = max(1, min(round(8 * scale), fitted.height // 3))
            vertical = Image.new("L", (1, height))
            vertical.putdata([round(255 * max(0, min(1, (y - top) / edge, (top + fitted.height - y) / edge)))
                              for y in range(height)])
            alpha = ImageChops.multiply(alpha, vertical.resize((width, height)))
        backdrop = Image.composite(artwork, gradient.resize((width, height)), alpha).convert("RGBA")

        # Subtle sakura-pink ambient radial bloom on top-left & micro dot matrix
        overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        ov_draw = ImageDraw.Draw(overlay)
        glow_rx, glow_ry = max(60, round(width * .34)), max(48, round(height * .95))
        for step in range(8, 0, -1):
            frac = step / 8
            a = round(5 * (1 - frac * .65))
            ov_draw.ellipse(
                (round(width * .05 - glow_rx * frac), round(height * .12 - glow_ry * frac),
                 round(width * .05 + glow_rx * frac), round(height * .12 + glow_ry * frac)),
                fill=(240, 156, 208, a),
            )
        step_px = max(12, round(16 * scale))
        dot_limit = min(width, max(left + round(fitted.width * .18), round(width * .52)))
        for gx in range(step_px, dot_limit, step_px):
            fade_dot = max(0.0, 1.0 - gx / max(1, dot_limit))
            da = round(14 * fade_dot)
            if da > 1:
                for gy in range(step_px // 2, height, step_px):
                    ov_draw.point((gx, gy), fill=(236, 238, 242, da))

        # Frosted sakura pill behind APEX LEGENDS eyebrow
        pill_x1 = inset
        pill_y1 = max(round(6 * scale), brand_y - round(3 * scale))
        pill_w = round((94 if compact else 104) * scale)
        pill_h = round((19 if compact else 21) * scale)
        ov_draw.rounded_rectangle(
            (pill_x1, pill_y1, pill_x1 + pill_w, pill_y1 + pill_h),
            radius=pill_h // 2, fill=(240, 156, 208, 30), outline=(240, 156, 208, 86), width=1,
        )

        # Sakura-to-coral gradient left accent rail + subtle top specular hairline
        rail_w = max(3, round(4 * scale))
        pink_rgb, coral_rgb = ImageColor.getrgb("#F5B0DC"), ImageColor.getrgb(ACCENT)
        for y in range(height):
            t = y / max(1, height - 1)
            rgb = tuple(round(p + (c - p) * t) for p, c in zip(pink_rgb, coral_rgb))
            ov_draw.line((1, y, rail_w, y), fill=(*rgb, 255))
        ov_draw.line((rail_w + 1, 1, width - 2, 1), fill=(255, 255, 255, 18))

        backdrop = Image.alpha_composite(backdrop, overlay)
        mask = rounded_image(width, height, 12, WHITE).getchannel("A")
        backdrop.putalpha(mask)
        backdrop.alpha_composite(rounded_image(width, height, 12, None, "#342F42"))
        self.bitmap = ImageTk.PhotoImage(backdrop, master=self)
        self.itemconfigure(self.backdrop, image=self.bitmap)

        dot_r = max(2, round(2.8 * scale))
        dot_cx = pill_x1 + round(11 * scale)
        dot_cy = pill_y1 + pill_h // 2
        self.coords(self.rule, dot_cx - dot_r, dot_cy - dot_r, dot_cx + dot_r, dot_cy + dot_r)
        self.coords(self.brand, dot_cx + round(8 * scale), pill_y1 + round(2.5 * scale))
        self.itemconfigure(self.brand, font=(NUMBERS, 9 if compact else 10, "bold"))
        self.coords(self.title, inset, title_y)
        self.itemconfigure(self.title, font=(FONT, 19 if compact else 24, "bold"))
        self.coords(self.description, inset, title_y + round((33 if compact else 42) * scale))
        text_width = width - 2 * inset
        if self.art_fraction < 1:
            text_width = min(text_width, left + round(fitted.width * .24) - inset)
        self.itemconfigure(self.description, width=max(1, text_width),
                           state="normal" if show_description else "hidden")


def table_scrollbars(table, parent, row):
    vertical = ttk.Scrollbar(parent, command=table.yview)
    horizontal = ttk.Scrollbar(parent, orient="horizontal", command=table.xview)
    vertical.grid(row=row, column=1, sticky="ns")
    horizontal.grid(row=row + 1, column=0, sticky="ew")

    def scrolled(first, last):
        horizontal.set(first, last)
        if float(first) == 0 and float(last) == 1:
            horizontal.grid_remove()
        else:
            horizontal.grid()

    table.configure(yscrollcommand=vertical.set, xscrollcommand=scrolled)


def monitor_indicator(parent, label, state, command):
    bar = tk.Frame(parent, background=SIDEBAR)
    bar.pack(side="bottom", fill="x", padx=13)
    button = ttk.Button(bar, style="Monitor.Nav.TButton", command=command, cursor="hand2")
    button.pack(fill="x")

    def refresh(*_):
        value = state.get()
        if getattr(button, "monitor_state", None) == value:
            return
        button.monitor_state = value
        button.dot = ImageTk.PhotoImage(rounded_image(7, 7, 4, MONITOR_COLORS[value]), master=bar)
        button.configure(text=f"  {label} · {value}", image=button.dot, compound="left")

    state.trace_add("write", refresh)
    refresh()
    return button


def icon_image(master, kind, color, *, size=20, fill=None):
    extent = size * 3
    picture = Image.new("RGBA", (extent, extent))
    draw = ImageDraw.Draw(picture)
    unit = extent / 24

    def coords(values):
        return tuple(round(value * unit) for value in values)

    def line(*points):
        draw.line(coords(points), fill=color, width=max(1, round(1.6 * unit)), joint="curve")

    def box(bounds, radius=0):
        draw.rounded_rectangle(coords(bounds), round(radius * unit), outline=color,
                               width=max(1, round(1.55 * unit)))

    def circle(bounds):
        draw.ellipse(coords(bounds), outline=color, width=max(1, round(1.55 * unit)))

    if kind == "overview":
        for bounds in ((3, 3, 10, 13), (14, 3, 21, 10), (3, 17, 10, 21), (14, 14, 21, 21)):
            box(bounds, 1.2)
    elif kind == "records":
        box((4, 5, 20, 9), 1)
        line(6, 9, 6, 20, 18, 20, 18, 9)
        line(10, 13, 14, 13)
    elif kind in ("capture", "summary"):
        box((3.5, 5.5, 20.5, 19), 2)
        circle((7, 8, 10, 11))
        line(5, 17, 9, 13, 12, 16, 16, 11, 20, 15)
    elif kind == "ranked":
        line(12, 3, 19, 6, 19, 13, 17, 17, 12, 21, 7, 17, 5, 13, 5, 6, 12, 3)
    elif kind == "pack":
        line(3, 8, 12, 3, 21, 8, 21, 17, 12, 22, 3, 17, 3, 8, 12, 13, 21, 8)
        line(12, 13, 12, 22)
    elif kind == "trophy":
        line(7, 4, 17, 4, 17, 10, 15, 14, 12, 15, 9, 14, 7, 10, 7, 4)
        line(7, 6, 3.5, 6, 4.5, 10, 8, 11)
        line(17, 6, 20.5, 6, 19.5, 10, 16, 11)
        line(12, 15, 12, 20)
        line(8, 20, 16, 20)
    elif kind == "bolt":
        line(14, 3, 5, 13, 11, 13, 10, 21, 19, 11, 13, 11, 14, 3)
    elif kind == "external":
        line(12, 5, 19, 5, 19, 12)
        line(19, 5, 10, 14)
        line(8, 7, 5, 7, 5, 19, 17, 19, 17, 16)
    elif kind == "local":
        box((3.5, 10, 20.5, 19), 1.5)
        line(4, 11, 7, 5, 17, 5, 20, 11)
        line(7, 15, 9, 15)
    elif kind == "refresh":
        draw.arc(coords((5, 5, 19, 19)), 25, 335, fill=color, width=max(1, round(1.6 * unit)))
        line(19, 4, 19, 10, 13, 10)
    else:
        circle((5, 5, 19, 19))
        for points in ((12, 3, 12, 8), (12, 16, 12, 21), (3, 12, 8, 12), (16, 12, 21, 12)):
            line(*points)
    picture = picture.resize((size, size), Image.Resampling.LANCZOS)
    if fill:
        tile_size = round(size * 1.78)
        tile = rounded_image(tile_size, tile_size, round(size * .36), fill)
        inset = (tile_size - size) // 2
        tile.alpha_composite(picture, (inset, inset))
        picture = tile
    return ImageTk.PhotoImage(picture, master=master)


def surface_label(parent, text="", *, color=INK, background=PAPER, size=10, bold=False, **options):
    return tk.Label(parent, text=text, background=background, foreground=color,
                    font=(FONT, size, "bold" if bold else "normal"), borderwidth=0, **options)


def site_brand(width):
    with Image.open(ASSETS / "site-brand.png") as brand:
        height = round(width * brand.height / brand.width)
        return ImageTk.PhotoImage(brand.resize((width, height), Image.Resampling.LANCZOS))


def set_window_icon(root):
    size = round(32 * root.winfo_fpixels("1i") / 96)
    dimensions = (size, size)
    with Image.open(APP_ICON) as icon:
        if dimensions in icon.ico.sizes():
            image = icon.ico.getimage(dimensions)
        else:
            image = icon.convert("RGBA").resize(dimensions, Image.Resampling.LANCZOS)
    root.iconphoto(False, ImageTk.PhotoImage(image, master=root))

