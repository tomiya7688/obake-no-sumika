"""Tk ウィンドウ共通の黒基調テーマ。

色はゲームの部屋（room.json）から取る。各ウィンドウは起動時に apply_theme() を呼び、
色を直書きせずこのモジュールの定数か名前付きスタイルを使う。
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

# 夜空の青黒（room.json のグラデーション #080a14〜#0f121e）
BG = "#080a14"
SURFACE = "#0f121e"
RAISED = "#1a2030"
RAISED_HOVER = "#242c42"
BORDER = "#2c364d"
# おばけの白
TEXT = "#ebece5"
# 漂う粒の青灰
MUTED = "#92a0af"
# 水の青緑
WATER = "#1d5664"
WATER_TEXT = "#7fc4d1"
# 目印の金
GOLD = "#cac27e"

DISABLED_TEXT = "#6b7684"
CHECKER_LIGHT = "#2a3042"
CHECKER_DARK = "#1c2130"
GRID_LINE = "#4a5468"

FONT_FAMILY = "Yu Gothic UI"

# 本文として読ませる文字と背景の組。テストで 4.5:1 以上を確認する。
READABLE_PAIRS: tuple[tuple[str, str], ...] = (
    (TEXT, BG),
    (TEXT, SURFACE),
    (TEXT, RAISED),
    (TEXT, RAISED_HOVER),
    (TEXT, WATER),
    (MUTED, BG),
    (MUTED, SURFACE),
    (WATER_TEXT, BG),
    (GOLD, BG),
)


def _linear(channel: int) -> float:
    value = channel / 255
    return value / 12.92 if value <= 0.03928 else ((value + 0.055) / 1.055) ** 2.4


def contrast_ratio(foreground: str, background: str) -> float:
    def luminance(color: str) -> float:
        red, green, blue = (int(color[i : i + 2], 16) for i in (1, 3, 5))
        return 0.2126 * _linear(red) + 0.7152 * _linear(green) + 0.0722 * _linear(blue)

    lighter, darker = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def apply_theme(root: tk.Misc) -> ttk.Style:
    """root 以下の ttk / tk 部品を黒基調にそろえる。部品を作る前に呼ぶ。"""
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=BG, foreground=TEXT, fieldbackground=SURFACE)
    style.configure(
        ".",
        bordercolor=BORDER,
        lightcolor=BORDER,
        darkcolor=BORDER,
        troughcolor=SURFACE,
        focuscolor=GOLD,
        selectbackground=WATER,
        selectforeground=TEXT,
        insertcolor=TEXT,
    )
    style.map(
        ".",
        foreground=[("disabled", DISABLED_TEXT)],
        background=[("disabled", BG)],
    )

    style.configure("TFrame", background=BG)
    style.configure("TLabel", background=BG, foreground=TEXT)
    style.configure("Title.TLabel", font=(FONT_FAMILY, 13, "bold"), foreground=GOLD)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("Status.TLabel", foreground=WATER_TEXT)
    style.configure("TLabelframe", background=BG, bordercolor=BORDER)
    style.configure("TLabelframe.Label", background=BG, foreground=GOLD)

    style.configure("TButton", background=RAISED, foreground=TEXT, padding=(5, 3))
    style.map(
        "TButton",
        background=[("pressed", WATER), ("active", RAISED_HOVER)],
        foreground=[("disabled", DISABLED_TEXT)],
    )
    for name in ("TCheckbutton", "TRadiobutton"):
        style.configure(
            name,
            background=BG,
            foreground=TEXT,
            indicatorbackground=SURFACE,
            indicatorforeground=GOLD,
        )
        style.map(
            name,
            background=[("active", BG)],
            indicatorbackground=[("selected", WATER), ("active", RAISED_HOVER)],
        )

    for name in ("TEntry", "TCombobox", "TSpinbox"):
        style.configure(name, fieldbackground=SURFACE, foreground=TEXT, insertcolor=TEXT)
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", SURFACE)],
        selectbackground=[("readonly", SURFACE)],
        selectforeground=[("readonly", TEXT)],
        foreground=[("readonly", TEXT)],
    )
    style.configure("TCombobox", arrowcolor=TEXT, background=RAISED)
    style.configure("TSpinbox", arrowcolor=TEXT, background=RAISED)
    style.configure("TScale", background=BG, troughcolor=SURFACE)
    style.configure("TScrollbar", background=RAISED, troughcolor=SURFACE, arrowcolor=TEXT)
    style.map("TScrollbar", background=[("active", RAISED_HOVER)])
    style.configure("TSeparator", background=BORDER)
    style.configure("TNotebook", background=BG)
    style.configure("TNotebook.Tab", background=RAISED, foreground=TEXT)
    style.map("TNotebook.Tab", background=[("selected", WATER)])
    style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE, foreground=TEXT)
    style.map("Treeview", background=[("selected", WATER)])

    # tk の部品（一覧・テキスト・キャンバス）と、コンボボックスの候補一覧
    root.option_add("*Listbox.background", SURFACE)
    root.option_add("*Listbox.foreground", TEXT)
    root.option_add("*Listbox.selectBackground", WATER)
    root.option_add("*Listbox.selectForeground", TEXT)
    root.option_add("*Listbox.highlightBackground", BORDER)
    root.option_add("*Listbox.highlightColor", GOLD)
    root.option_add("*Listbox.relief", "flat")
    root.option_add("*Text.background", SURFACE)
    root.option_add("*Text.foreground", TEXT)
    root.option_add("*Text.insertBackground", TEXT)
    root.option_add("*Text.selectBackground", WATER)
    root.option_add("*Text.selectForeground", TEXT)
    root.option_add("*Text.highlightBackground", BORDER)
    root.option_add("*Text.highlightColor", GOLD)
    root.option_add("*Text.relief", "flat")
    root.option_add("*Canvas.background", BG)
    root.option_add("*Canvas.highlightBackground", BORDER)
    root.option_add("*TCombobox*Listbox.background", SURFACE)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", WATER)
    root.option_add("*TCombobox*Listbox.selectForeground", TEXT)
    if isinstance(root, (tk.Tk, tk.Toplevel)):
        root.configure(background=BG)
    return style
