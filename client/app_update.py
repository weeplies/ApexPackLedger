"""Version display and GitHub Releases link for the standalone ApexPackLedger app."""
import os
import tkinter as tk
from tkinter import ttk
import webbrowser

from appearance import FONT, MUTED, SIDEBAR

VERSION = "1.0.16"
RELEASES_URL = os.environ.get("APEX_RELEASES_URL", "https://github.com/weeplies/ApexPackLedger/releases")


def update_button(sidebar, _product, _close, _busy):
    bar = tk.Frame(sidebar, background=SIDEBAR)
    bar.pack(side="bottom", fill="x", padx=13, pady=(0, 8))
    ttk.Button(
        bar, text="检查更新", style="Nav.TButton",
        command=lambda: webbrowser.open(RELEASES_URL),
    ).pack(fill="x")
    tk.Label(bar, text=f"v{VERSION}", background=SIDEBAR, foreground=MUTED, font=(FONT, 8)).pack(
        anchor="w", padx=12, pady=(2, 0))
    return bar
