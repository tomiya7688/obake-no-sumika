"""Pixel object editor and habitat placement tool for Obake no Sumika."""

from __future__ import annotations

import tkinter as tk
import uuid
from pathlib import Path
from tkinter import colorchooser, messagebox, ttk

from PIL import Image, ImageDraw, ImageTk

from engine import ui_theme
from engine.pixel_object_repository import PixelObjectRepository
from engine.placement_repository import PlacementRepository, normalize_tag
from engine.playtest_ui import PlaytestLauncher
from engine.room_repository import RoomRepository
from engine.scroll_frame import ScrollFrame, open_within_screen

PROJECT_DIR = Path(__file__).resolve().parent
OBJECT_DIR = PROJECT_DIR / "objects"
PLACEMENTS_PATH = PROJECT_DIR / "placed_objects.json"
PREVIEW_PATH = PROJECT_DIR / "assets" / "editor_cave_preview.png"
ROOM_PATH = PROJECT_DIR / "room.json"
ROOM = RoomRepository(ROOM_PATH).load()
GAME_SIZE = (ROOM.width, ROOM.height)
PREVIEW_SIZE = (480, round(480 * ROOM.height / ROOM.width))


Size = tuple[int, int]

# 1文字キー（小文字）から道具の識別子へ。描画キャンバスにフォーカスがあるときだけ効く。
# {"責務": "道具切替キーと道具の表示名の対応を定める",
#  "処理": "キーの小文字を tool_var の値へ写す辞書",
#  "引数": [],
#  "戻り値": ["辞書"]}
TOOL_KEYS: dict[str, str] = {"p": "pencil", "e": "eraser", "i": "eyedropper", "f": "fill"}
TOOL_LABELS: dict[str, str] = {
    "pencil": "えんぴつ",
    "eraser": "透明消しゴム",
    "eyedropper": "スポイト",
    "fill": "塗りつぶし",
}
# 文字入力欄のTkクラス名。ここにフォーカスがあるときはCtrl+Zを入力側へ渡す。
TEXT_ENTRY_CLASSES = frozenset(
    {"Entry", "TEntry", "Text", "Combobox", "TCombobox", "Spinbox", "TSpinbox"}
)
# Tk の event.state でCtrlが押されているビット（Windows/Linux共通の 0x0004）。
CONTROL_KEY_STATE = 0x0004


# {"責務": "JSONから読んだ値を整数として取り出す",
#  "処理": "int・float・str だけを int に変換し、それ以外は TypeError にする",
#  "引数": ["value: 読み取る値"],
#  "戻り値": ["変換した整数"]}
def _as_int(value: object) -> int:
    if isinstance(value, (int, float, str)):
        return int(value)
    raise TypeError(f"expected a number, got {type(value).__name__}")


# {"責務": "JSONから読んだ値を画像パスの文字列として取り出す",
#  "処理": "文字列だけを通し、それ以外は TypeError にする",
#  "引数": ["value: 読み取る値"],
#  "戻り値": ["文字列"]}
def _as_text(value: object) -> str:
    if isinstance(value, str):
        return value
    raise TypeError(f"expected text, got {type(value).__name__}")


def preview_scale(
    game_size: Size | None = None, preview_size: Size | None = None
) -> tuple[float, float]:
    """Game pixels per preview pixel on each axis, derived from room.json.

    Sizes default to the module constants at call time so tests and any later room
    reload see the current values. RoomRepository enforces an exact 16:9 room, so
    both axes always share the same scale.
    """
    game = GAME_SIZE if game_size is None else game_size
    preview = PREVIEW_SIZE if preview_size is None else preview_size
    return game[0] / preview[0], game[1] / preview[1]


def game_to_preview(
    x: float, y: float, game_size: Size | None = None, preview_size: Size | None = None
) -> tuple[float, float]:
    scale_x, scale_y = preview_scale(game_size, preview_size)
    return x / scale_x, y / scale_y


def game_length_to_preview(
    length: float, game_size: Size | None = None, preview_size: Size | None = None
) -> float:
    return length / preview_scale(game_size, preview_size)[0]


def preview_to_game(
    x: float,
    y: float,
    game_size: Size | None = None,
    preview_size: Size | None = None,
    clamp: bool = True,
) -> tuple[int, int]:
    """Map a preview point to room coordinates, clamped inside the room by default."""
    scale_x, scale_y = preview_scale(game_size, preview_size)
    # round() may move a non-integer scale (e.g. 1280 / 480) by one game pixel.
    game_x, game_y = round(x * scale_x), round(y * scale_y)
    game = GAME_SIZE if game_size is None else game_size
    if not clamp:
        return game_x, game_y
    return max(0, min(game[0], game_x)), max(0, min(game[1], game_y))


def preview_rect(
    center_x: float,
    center_y: float,
    width: float,
    source_size: Size,
    game_size: Size | None = None,
    preview_size: Size | None = None,
) -> tuple[int, int, int, int]:
    """Preview pixel box (left, top, width, height) a placement is drawn in.

    Drawing and click hit tests both use this box, so every visible pixel of a
    sprite selects it, even for tiny objects whose size is rounded up.
    """
    box_width = max(2, round(game_length_to_preview(width, game_size, preview_size)))
    box_height = max(1, round(source_size[1] * box_width / source_size[0]))
    preview_x, preview_y = game_to_preview(center_x, center_y, game_size, preview_size)
    return (
        round(preview_x - box_width / 2),
        round(preview_y - box_height / 2),
        box_width,
        box_height,
    )


EDITOR_PIXELS = 512
CANVAS_SIZES = (16, 32, 64, 128)
EXPORT_SIZE = 1024
PLACEMENT_REPOSITORY = PlacementRepository(
    PROJECT_DIR,
    PLACEMENTS_PATH,
    (ROOM.width, ROOM.height),
)
PIXEL_OBJECT_REPOSITORY = PixelObjectRepository(
    PROJECT_DIR,
    OBJECT_DIR,
    CANVAS_SIZES,
    EXPORT_SIZE,
)
BUILTIN_LIBRARY = {
    "spring": ("湧き水", 204),
    "small_rock": ("小さな岩", 42),
    "large_rock": ("大きな岩", 72),
    "gray_found_item": ("灰色の拾い物", 24),
    "game_device": ("ゲーム機", 32),
}


class ObjectEditor:
    # {"責務": "オブジェクトエディターの窓・状態・画面部品を組み立てる",
    #  "処理": "窓の大きさと最小サイズを設定し、状態変数を作ってからUIと一覧を描画する",
    #  "引数": ["root: 編集窓にするTk root"],
    #  "戻り値": []}
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("おばけの住処　オブジェクトエディター")
        # 最小高さは768pxの画面の作業領域（約728px）に、タイトルバー約31pxを足した分へ収まる値にする（Issue #131）。
        # 幅は変えない。高さが足りないぶんは ScrollFrame のスクロールで全ボタンへ届く。
        self.root.minsize(1160, 680)
        # 小さい画面では画面に収めて上端に置く（最小サイズを設定した後に開く）
        open_within_screen(self.root, 1380, 860)
        ui_theme.apply(self.root)

        self.canvas_size = 32
        self.pixels: list[list[str | None]] = self.blank_pixels(self.canvas_size)
        self.undo_stack: list[list[list[str | None]]] = []
        # やり直し用の履歴。新しい描画や変形をすると捨てる（snapshot 参照）。
        self.redo_stack: list[list[list[str | None]]] = []
        self.color = "#e8e4d4"
        self.tool = "pencil"
        self.painting = False
        self.last_cell: tuple[int, int] | None = None
        self.placements = PLACEMENT_REPOSITORY.load_editable()
        self.load_problems = PLACEMENT_REPOSITORY.load_problems()
        self.selected_placement: int | None = None
        self.drag_offset = (0, 0)
        self.dragging_placement = False
        self.preview_photo: ImageTk.PhotoImage | None = None
        self.preview_base = self.load_preview_base()

        self.size_var = tk.IntVar(value=self.canvas_size)
        self.zoom_var = tk.IntVar(value=100)
        self.name_var = tk.StringVar(value="あたらしいもの")
        self.tool_var = tk.StringVar(value="pencil")
        self.x_var = tk.IntVar(value=480)
        self.y_var = tk.IntVar(value=330)
        self.width_var = tk.IntVar(value=64)
        self.tag_var = tk.StringVar(value="")
        self.visible_var = tk.BooleanVar(value=True)
        self.status_var = tk.StringVar(value="左クリックで描く／右クリックで透明にします")
        self._playtest = PlaytestLauncher(self.root, PROJECT_DIR, self.status_var)
        self.show_grid_var = tk.BooleanVar(value=True)
        self.brush_size_var = tk.IntVar(value=1)

        self.build_ui()
        self.redraw_editor()
        self.refresh_placement_list()
        self.refresh_library_list()
        self.redraw_preview()
        if self.load_problems:
            self.status_var.set("配置データに読込エラーがあります。保存時に確認します。")
            messagebox.showwarning("読込エラー", self.problem_text())

    def problem_text(self) -> str:
        shown = self.load_problems[:10]
        more = len(self.load_problems) - len(shown)
        lines = ["placed_objects.json に読み込めない配置があります:", *shown]
        if more > 0:
            lines.append(f"ほか{more}件")
        return "\n".join(lines)

    def save_placements(self) -> bool:
        """Save placements, never silently dropping entries the load skipped."""
        if self.load_problems:
            if not messagebox.askyesno(
                "読込エラーを破棄して保存",
                self.problem_text() + "\n\n保存するとこれらは失われます。破棄して保存しますか？",
            ):
                self.status_var.set("読込エラーがあるため保存していません。")
                return False
            self.load_problems = []
        PLACEMENT_REPOSITORY.save_editable(self.placements)
        return True

    def save_and_playtest(self) -> None:
        """配置を保存できたときだけ、検証してゲームを起動する（共通のプレイテスト導線）。"""
        self._playtest.save_and_playtest(self.save_placements)

    @staticmethod
    def blank_pixels(size: int) -> list[list[str | None]]:
        return [[None for _ in range(size)] for _ in range(size)]

    def editor_extent(self) -> float:
        return EDITOR_PIXELS * self.zoom_var.get() / 100

    def editor_cell_size(self) -> float:
        return self.editor_extent() / self.canvas_size

    def load_preview_base(self) -> Image.Image:
        if PREVIEW_PATH.exists():
            return (
                Image.open(PREVIEW_PATH)
                .convert("RGBA")
                .resize(PREVIEW_SIZE, Image.Resampling.LANCZOS)
            )
        image = Image.new("RGBA", PREVIEW_SIZE, "#080b15")
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 226, PREVIEW_SIZE[0], PREVIEW_SIZE[1]), fill="#090d17")
        draw.ellipse((205, 203, 307, 229), fill="#08202a")
        draw.rectangle((226, 211, 282, 218), fill="#1d5664")
        return image

    # {"責務": "編集画面の部品を作って配置する",
    #  "処理": "キャンバスサイズ・表示倍率・ブラシサイズの選択肢を文字列にしてコンボボックスへ渡す",
    #  "引数": [],
    #  "戻り値": []}
    def build_ui(self) -> None:
        # Pack the status bar before the panels so it keeps its row when the
        # window is shorter than the panels (Issue #128).
        self.status_label = ttk.Label(
            self.root, textvariable=self.status_var, style=ui_theme.STATUS_LABEL, padding=(12, 4)
        )
        self.status_label.pack(side="bottom", fill="x")
        # Wrap long messages (e.g. saved file names) instead of cutting them off.
        self.status_label.bind(
            "<Configure>",
            lambda event: self.status_label.configure(wraplength=max(200, event.width - 24)),
        )
        # The panels scroll when the window is shorter than they are, so every
        # control stays reachable at any window size (Issue #131).
        self.scroll_area = ScrollFrame(self.root)
        self.scroll_area.pack(fill="both", expand=True)
        outer = ttk.Frame(self.scroll_area.body, padding=12)
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=0)
        outer.columnconfigure(1, weight=0)
        outer.columnconfigure(2, weight=1)
        outer.rowconfigure(0, weight=1)

        editor = ttk.Frame(outer)
        editor.grid(row=0, column=0, sticky="n")
        ttk.Label(editor, text="1. オブジェクトを描く", style=ui_theme.TITLE_LABEL).pack(anchor="w")
        draw_holder = ttk.Frame(editor, width=EDITOR_PIXELS + 18, height=EDITOR_PIXELS + 18)
        draw_holder.pack_propagate(False)
        draw_holder.pack(pady=(8, 6))
        self.draw_canvas = tk.Canvas(
            draw_holder,
            width=EDITOR_PIXELS,
            height=EDITOR_PIXELS,
            highlightthickness=1,
            cursor="crosshair",
        )
        draw_scroll_y = ttk.Scrollbar(
            draw_holder, orient="vertical", command=self.draw_canvas.yview
        )
        draw_scroll_x = ttk.Scrollbar(
            draw_holder, orient="horizontal", command=self.draw_canvas.xview
        )
        self.draw_canvas.configure(
            xscrollcommand=draw_scroll_x.set,
            yscrollcommand=draw_scroll_y.set,
        )
        self.draw_canvas.grid(row=0, column=0, sticky="nsew")
        draw_scroll_y.grid(row=0, column=1, sticky="ns")
        draw_scroll_x.grid(row=1, column=0, sticky="ew")
        draw_holder.columnconfigure(0, weight=1)
        draw_holder.rowconfigure(0, weight=1)
        self.draw_canvas.bind("<ButtonPress-1>", self.begin_paint)
        self.draw_canvas.bind("<B1-Motion>", self.continue_paint)
        self.draw_canvas.bind("<ButtonRelease-1>", self.end_paint)
        self.draw_canvas.bind("<ButtonPress-3>", self.begin_erase)
        self.draw_canvas.bind("<B3-Motion>", self.continue_erase)
        self.draw_canvas.bind("<ButtonRelease-3>", self.end_paint)
        self.draw_canvas.bind("<Control-MouseWheel>", self.zoom_with_wheel)
        # 描画キャンバスを押したときだけフォーカスを移し、1文字キーの道具切替を効かせる。
        # 入力欄（名前・タグ）で文字を打つときは道具が変わらないようにするため。
        self.draw_canvas.bind("<ButtonPress-1>", self.focus_draw_canvas, add="+")
        self.draw_canvas.bind("<ButtonPress-3>", self.focus_draw_canvas, add="+")
        self.draw_canvas.bind("<KeyPress>", self.select_tool_by_key)
        # Ctrl+Z は「1つ戻す」ボタンと同じ動作にする。
        self.root.bind("<Control-z>", self.undo_shortcut)
        # Ctrl+Y と Ctrl+Shift+Z（Tk では Shift で keysym が大文字の Z になる）は「やり直す」ボタンと同じ動作にする。
        self.root.bind("<Control-y>", self.redo_shortcut)
        self.root.bind("<Control-Z>", self.redo_shortcut)

        tools = ttk.LabelFrame(outer, text="キャンバスと色", padding=10)
        tools.grid(row=0, column=1, padx=12, sticky="ns")
        ttk.Label(tools, text="キャンバス").grid(row=0, column=0, sticky="w")
        ttk.Combobox(
            tools,
            textvariable=self.size_var,
            values=tuple(str(size) for size in CANVAS_SIZES),
            width=8,
            state="readonly",
        ).grid(row=1, column=0, sticky="ew", pady=(2, 4))
        ttk.Button(tools, text="この大きさで新規", command=self.new_canvas).grid(
            row=2, column=0, sticky="ew", pady=(0, 12)
        )

        ttk.Label(tools, text="編集表示倍率").grid(row=3, column=0, sticky="w")
        zoom_box = ttk.Combobox(
            tools,
            textvariable=self.zoom_var,
            values=("50", "100", "150", "200", "300", "400"),
            width=8,
            state="readonly",
        )
        zoom_box.grid(row=4, column=0, sticky="ew", pady=(2, 4))
        zoom_box.bind("<<ComboboxSelected>>", self.zoom_changed)
        ttk.Label(tools, text="%　Ctrl+ホイールでも変更", style=ui_theme.MUTED_LABEL).grid(
            row=5, column=0, sticky="w", pady=(0, 10)
        )
        ttk.Checkbutton(
            tools,
            text="グリッドを表示",
            variable=self.show_grid_var,
            command=self.redraw_editor,
        ).grid(row=6, column=0, sticky="w", pady=(0, 10))

        ttk.Label(tools, text="Brush size (cells)").grid(row=7, column=1, sticky="w", padx=(12, 0))
        ttk.Combobox(
            tools,
            textvariable=self.brush_size_var,
            values=("1", "3", "5"),
            width=5,
            state="readonly",
        ).grid(row=7, column=2, sticky="w")

        self.color_button = tk.Button(
            tools,
            text="色を選ぶ",
            command=self.choose_color,
        )
        self.show_color()
        self.color_button.grid(row=7, column=0, sticky="ew", pady=(0, 8))
        ttk.Radiobutton(tools, text="えんぴつ", variable=self.tool_var, value="pencil").grid(
            row=8, column=0, sticky="w"
        )
        ttk.Radiobutton(tools, text="透明消しゴム", variable=self.tool_var, value="eraser").grid(
            row=9, column=0, sticky="w"
        )
        ttk.Radiobutton(tools, text="スポイト", variable=self.tool_var, value="eyedropper").grid(
            row=10, column=0, sticky="w"
        )
        ttk.Radiobutton(tools, text="塗りつぶし", variable=self.tool_var, value="fill").grid(
            row=11, column=0, sticky="w"
        )
        # 「1つ戻す」「やり直す」を1行に並べる（列を増やすと他の行の幅が変わるため）。
        undo_row = ttk.Frame(tools)
        undo_row.grid(row=12, column=0, sticky="ew", pady=(12, 4))
        ttk.Button(undo_row, text="1つ戻す", command=self.undo).pack(
            side="left", expand=True, fill="x"
        )
        ttk.Button(undo_row, text="やり直す", command=self.redo).pack(
            side="left", expand=True, fill="x", padx=(4, 0)
        )
        ttk.Button(tools, text="背景を全部透明", command=self.clear_canvas).grid(
            row=13, column=0, sticky="ew"
        )
        ttk.Button(tools, text="左右反転", command=self.flip_horizontal).grid(
            row=14, column=0, sticky="ew", pady=(12, 4)
        )
        ttk.Button(tools, text="上下反転", command=self.flip_vertical).grid(
            row=15, column=0, sticky="ew"
        )
        ttk.Button(tools, text="右90度回転", command=self.rotate_clockwise).grid(
            row=16, column=0, sticky="ew", pady=(12, 4)
        )
        ttk.Button(tools, text="左90度回転", command=self.rotate_counterclockwise).grid(
            row=17, column=0, sticky="ew"
        )

        ttk.Separator(tools).grid(row=18, column=0, sticky="ew", pady=14)
        ttk.Label(tools, text="オブジェクト名").grid(row=19, column=0, sticky="w")
        ttk.Entry(tools, textvariable=self.name_var, width=20).grid(
            row=20, column=0, sticky="ew", pady=(2, 6)
        )
        ttk.Button(tools, text="1024×1024 PNGで保存", command=self.save_png).grid(
            row=21, column=0, sticky="ew"
        )
        ttk.Label(
            tools,
            text="透明部分も含め、常に\n1024×1024で保存します。",
            style=ui_theme.MUTED_LABEL,
            justify="left",
        ).grid(row=22, column=0, sticky="w", pady=(7, 0))

        placement = ttk.Frame(outer)
        placement.grid(row=0, column=2, sticky="nsew")
        placement.columnconfigure(0, weight=1)
        ttk.Label(placement, text="2. おばけの住処に置く", style=ui_theme.TITLE_LABEL).grid(
            row=0, column=0, sticky="w"
        )
        ttk.Label(
            placement,
            text="住処をクリックすると中心位置が決まります。",
            style=ui_theme.MUTED_LABEL,
        ).grid(row=1, column=0, sticky="w", pady=(2, 6))
        self.preview_canvas = tk.Canvas(
            placement,
            width=PREVIEW_SIZE[0],
            height=PREVIEW_SIZE[1],
            highlightthickness=1,
            cursor="crosshair",
        )
        self.preview_canvas.grid(row=2, column=0, sticky="w")
        self.preview_canvas.bind("<ButtonPress-1>", self.preview_press)
        self.preview_canvas.bind("<B1-Motion>", self.preview_drag)
        self.preview_canvas.bind("<ButtonRelease-1>", self.preview_release)

        settings = ttk.LabelFrame(placement, text="配置", padding=10)
        settings.grid(row=3, column=0, sticky="ew", pady=(10, 8))
        settings.columnconfigure(1, weight=1)
        ttk.Label(settings, text="横位置").grid(row=0, column=0, sticky="w")
        ttk.Spinbox(
            settings,
            from_=0,
            to=GAME_SIZE[0],
            textvariable=self.x_var,
            width=7,
            command=self.redraw_preview,
        ).grid(row=0, column=1, sticky="w")
        ttk.Label(settings, text="縦位置").grid(row=0, column=2, padx=(14, 0), sticky="w")
        ttk.Spinbox(
            settings,
            from_=0,
            to=GAME_SIZE[1],
            textvariable=self.y_var,
            width=7,
            command=self.redraw_preview,
        ).grid(row=0, column=3, sticky="w")
        ttk.Label(settings, text="ゲーム内の幅").grid(row=1, column=0, sticky="w", pady=(8, 0))
        scale = ttk.Scale(
            settings,
            from_=8,
            to=512,
            variable=self.width_var,
            command=self.scale_changed,
        )
        scale.grid(row=1, column=1, columnspan=2, sticky="ew", pady=(8, 0))
        self.width_label = ttk.Label(settings, text="64 px", width=8)
        self.width_label.grid(row=1, column=3, sticky="e", pady=(8, 0))
        ttk.Label(settings, text="会話用タグ").grid(row=2, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(settings, textvariable=self.tag_var).grid(
            row=2, column=1, columnspan=3, sticky="ew", pady=(8, 0)
        )
        ttk.Checkbutton(
            settings,
            text="ゲーム開始時から表示する",
            variable=self.visible_var,
            command=self.redraw_preview,
        ).grid(row=3, column=0, columnspan=4, sticky="w", pady=(7, 0))
        ttk.Label(
            settings,
            text="タグは配置ごとに一意。会話エディタから移動・取り出す・しまう対象にできます。\n"
            "縦横比は固定。保存画像の1024pxとは別の表示サイズです。",
            style=ui_theme.MUTED_LABEL,
        ).grid(row=4, column=0, columnspan=4, sticky="w", pady=(5, 0))

        buttons = ttk.Frame(placement)
        buttons.grid(row=4, column=0, sticky="ew")
        ttk.Button(buttons, text="新しく住処に置く", command=self.add_to_habitat).pack(side="left")
        ttk.Button(buttons, text="選択中の位置・大きさを更新", command=self.update_placement).pack(
            side="left", padx=6
        )
        ttk.Button(buttons, text="選択中を住処から外す", command=self.delete_placement).pack(
            side="left"
        )
        ttk.Button(buttons, text="保存してテスト", command=self.save_and_playtest).pack(
            side="left", padx=6
        )

        ttk.Label(placement, text="住処に置かれているもの").grid(
            row=5, column=0, sticky="w", pady=(12, 3)
        )
        # Keep the right panel short enough to fit the 860px window above the
        # status bar; the lists scroll (Issue #128).
        self.placement_list = tk.Listbox(placement, height=5, exportselection=False)
        self.placement_list.grid(row=6, column=0, sticky="ew")
        self.placement_list.bind("<<ListboxSelect>>", self.select_placement)

        ttk.Label(placement, text="保存済みオブジェクト（何度でも挿入できます）").grid(
            row=7, column=0, sticky="w", pady=(10, 3)
        )
        self.library_list = tk.Listbox(placement, height=4, exportselection=False)
        self.library_list.grid(row=8, column=0, sticky="ew")
        library_buttons = ttk.Frame(placement)
        library_buttons.grid(row=9, column=0, sticky="w", pady=(4, 0))
        ttk.Button(
            library_buttons,
            text="選択した画像を住処に挿入",
            command=self.insert_library_object,
        ).pack(side="left")
        ttk.Button(
            library_buttons,
            text="編集キャンバスへ読み込む",
            command=self.load_library_object,
        ).pack(side="left", padx=6)

    # {"責務": "変更の直前の画素を取り消し履歴へ積む",
    #  "処理": "現在の画素を複製して undo_stack に積み、40件を超えた古い履歴を捨てる。新しい変更なので、やり直し履歴 redo_stack は空にする",
    #  "引数": [],
    #  "戻り値": ["なし"]}
    def snapshot(self) -> None:
        self.undo_stack.append([row[:] for row in self.pixels])
        self.undo_stack = self.undo_stack[-40:]
        self.redo_stack.clear()

    def new_canvas(self) -> None:
        new_size = int(self.size_var.get())
        if any(value is not None for row in self.pixels for value in row):
            if not messagebox.askyesno("新規キャンバス", "いまの絵を消して作り直しますか？"):
                self.size_var.set(self.canvas_size)
                return
        self.canvas_size = new_size
        self.pixels = self.blank_pixels(new_size)
        self.undo_stack.clear()
        self.redo_stack.clear()
        if new_size == 128 and self.zoom_var.get() < 200:
            self.zoom_var.set(200)
        self.redraw_editor()
        self.redraw_preview()

    def zoom_changed(self, _event: tk.Event | None = None) -> None:
        self.redraw_editor()

    def zoom_with_wheel(self, event: tk.Event) -> str:
        values = (50, 100, 150, 200, 300, 400)
        current = self.zoom_var.get()
        index = min(range(len(values)), key=lambda item: abs(values[item] - current))
        index += 1 if event.delta > 0 else -1
        self.zoom_var.set(values[max(0, min(len(values) - 1, index))])
        self.redraw_editor()
        return "break"

    def show_color(self) -> None:
        """Paint the colour button with the current colour and readable text."""
        text = ui_theme.readable_text(self.color)
        self.color_button.configure(
            bg=self.color, fg=text, activebackground=self.color, activeforeground=text
        )

    def choose_color(self) -> None:
        chosen = colorchooser.askcolor(self.color, title="描く色を選ぶ")[1]
        if chosen:
            self.color = chosen.lower()
            self.tool_var.set("pencil")
            self.show_color()

    def clear_canvas(self) -> None:
        if any(value is not None for row in self.pixels for value in row):
            self.snapshot()
        self.pixels = self.blank_pixels(self.canvas_size)
        self.redraw_editor()
        self.redraw_preview()

    # {"責務": "直前の描画操作を1つ取り消す",
    #  "処理": "描画中のストロークを終えてから、履歴が空でなければ現在の画素をやり直し履歴へ積み、直前の画素へ戻して再描画する",
    #  "引数": [],
    #  "戻り値": ["なし"]}
    def undo(self) -> None:
        # 取り消し後にボタンを押したままドラッグしても、履歴にない描画を再開しないよう先に止める。
        self.painting = False
        self.last_cell = None
        if not self.undo_stack:
            return
        self.redo_stack.append([row[:] for row in self.pixels])
        self.redo_stack = self.redo_stack[-40:]
        self.pixels = self.undo_stack.pop()
        self.redraw_editor()
        self.redraw_preview()

    # {"責務": "取り消した操作を1つやり直す",
    #  "処理": "描画中のストロークを終えてから、やり直し履歴が空でなければ現在の画素を取り消し履歴へ積み、やり直し履歴の画素へ進めて再描画する",
    #  "引数": [],
    #  "戻り値": ["なし"]}
    def redo(self) -> None:
        # undo と同じく、やり直し後にドラッグしても履歴にない描画を再開しないよう先に止める。
        self.painting = False
        self.last_cell = None
        if not self.redo_stack:
            return
        self.undo_stack.append([row[:] for row in self.pixels])
        self.undo_stack = self.undo_stack[-40:]
        self.pixels = self.redo_stack.pop()
        self.redraw_editor()
        self.redraw_preview()

    # {"責務": "Ctrl+Zで1つ戻す操作を受け付ける（入力欄では入力側の既定動作に任せる）",
    #  "処理": "フォーカス先が文字入力欄（Entry/Text/Combobox/Spinbox）なら何もせず既定動作へ渡す。それ以外はundoを行い既定動作を止める",
    #  "引数": ["event: キー入力イベント（event.widgetの種類を見る。Noneなら入力欄ではないものとする）"],
    #  "戻り値": ["'break': 既定動作を止めた。None: 入力欄のため既定動作へ渡した"]}
    def undo_shortcut(self, event: tk.Event | None = None) -> str | None:
        if event is not None and event.widget.winfo_class() in TEXT_ENTRY_CLASSES:
            return None
        self.undo()
        return "break"

    # {"責務": "Ctrl+Y・Ctrl+Shift+Zでやり直す操作を受け付ける（入力欄では入力側の既定動作に任せる）",
    #  "処理": "フォーカス先が文字入力欄なら何もせず既定動作へ渡す。それ以外はredoを行い既定動作を止める",
    #  "引数": ["event: キー入力イベント（event.widgetの種類を見る。Noneなら入力欄ではないものとする）"],
    #  "戻り値": ["'break': 既定動作を止めた。None: 入力欄のため既定動作へ渡した"]}
    def redo_shortcut(self, event: tk.Event | None = None) -> str | None:
        if event is not None and event.widget.winfo_class() in TEXT_ENTRY_CLASSES:
            return None
        self.redo()
        return "break"

    # {"責務": "描画キャンバスにフォーカスを移す",
    #  "処理": "押されたキャンバスへフォーカスを移し、1文字キーの道具切替を受け取れるようにする",
    #  "引数": ["_event: マウス押下イベント（使わない）"],
    #  "戻り値": ["なし"]}
    def focus_draw_canvas(self, _event: tk.Event | None = None) -> None:
        self.draw_canvas.focus_set()

    # {"責務": "1文字キーで道具を切り替える（P=えんぴつ、E=透明消しゴム、I=スポイト、F=塗りつぶし）",
    #  "処理": "Ctrlを含まないキーを小文字にしてTOOL_KEYSを引き、対応する道具があれば切り替えて状態欄に表示する",
    #  "引数": ["event: キー入力イベント（keysymとstateを使う）"],
    #  "戻り値": ["なし"]}
    def select_tool_by_key(self, event: tk.Event) -> None:
        # Tk の state は環境により int または str で届くため、int のときだけCtrlを判定する。
        if isinstance(event.state, int) and event.state & CONTROL_KEY_STATE:
            return
        tool = TOOL_KEYS.get(str(event.keysym).lower())
        if tool is None:
            return
        self.tool_var.set(tool)
        self.status_var.set(f"道具を「{TOOL_LABELS[tool]}」に切り替えました。")

    def flip_horizontal(self) -> None:
        self.snapshot()
        self.pixels = self.flipped_horizontal(self.pixels)
        self.redraw_editor()
        self.redraw_preview()
        self.status_var.set("左右反転しました。")

    def flip_vertical(self) -> None:
        self.snapshot()
        self.pixels = self.flipped_vertical(self.pixels)
        self.redraw_editor()
        self.redraw_preview()
        self.status_var.set("上下反転しました。")

    def rotate_clockwise(self) -> None:
        self.snapshot()
        self.pixels = self.rotated_clockwise(self.pixels)
        self.redraw_editor()
        self.redraw_preview()
        self.status_var.set("右に90度回転しました。")

    def rotate_counterclockwise(self) -> None:
        self.snapshot()
        self.pixels = self.rotated_counterclockwise(self.pixels)
        self.redraw_editor()
        self.redraw_preview()
        self.status_var.set("左に90度回転しました。")

    @staticmethod
    def flipped_horizontal(pixels: list[list[str | None]]) -> list[list[str | None]]:
        return [list(reversed(row)) for row in pixels]

    @staticmethod
    def flipped_vertical(pixels: list[list[str | None]]) -> list[list[str | None]]:
        return [row[:] for row in reversed(pixels)]

    @staticmethod
    def rotated_clockwise(pixels: list[list[str | None]]) -> list[list[str | None]]:
        size = len(pixels)
        return [[pixels[size - 1 - x][y] for x in range(size)] for y in range(size)]

    @staticmethod
    def rotated_counterclockwise(pixels: list[list[str | None]]) -> list[list[str | None]]:
        size = len(pixels)
        return [[pixels[x][size - 1 - y] for x in range(size)] for y in range(size)]

    def begin_paint(self, event: tk.Event) -> None:
        tool = self.tool_var.get()
        if tool == "eyedropper":
            self.pick_color(event)
            return
        if tool == "fill":
            self.snapshot()
            self.fill_event(event)
            return
        self.snapshot()
        self.painting = True
        self.last_cell = None
        self.paint_event(event, tool == "eraser")

    def begin_erase(self, event: tk.Event) -> None:
        self.snapshot()
        self.painting = True
        self.last_cell = None
        self.paint_event(event, True)

    def continue_paint(self, event: tk.Event) -> None:
        if self.painting:
            self.paint_event(event, self.tool_var.get() == "eraser")

    def continue_erase(self, event: tk.Event) -> None:
        if self.painting:
            self.paint_event(event, True)

    def end_paint(self, _event: tk.Event) -> None:
        self.painting = False
        self.last_cell = None
        self.redraw_preview()

    def event_cell(self, event: tk.Event) -> tuple[int, int]:
        cell = self.editor_cell_size()
        canvas_x = self.draw_canvas.canvasx(event.x)
        canvas_y = self.draw_canvas.canvasy(event.y)
        x = max(0, min(self.canvas_size - 1, int(canvas_x / cell)))
        y = max(0, min(self.canvas_size - 1, int(canvas_y / cell)))
        return x, y

    def pick_color(self, event: tk.Event) -> None:
        x, y = self.event_cell(event)
        picked = self.pixels[y][x]
        if picked is None:
            self.status_var.set("透明セルです。色は変更していません。")
            return
        self.color = picked
        self.show_color()
        self.tool_var.set("pencil")
        self.status_var.set(f"色を拾いました: {self.color}")

    def fill_event(self, event: tk.Event) -> None:
        x, y = self.event_cell(event)
        target = self.pixels[y][x]
        replacement = self.color
        if target == replacement:
            self.status_var.set("同じ色なので塗りつぶしませんでした。")
            return
        filled = self.fill_region(x, y, target, replacement)
        self.redraw_editor()
        self.redraw_preview()
        self.status_var.set(f"{filled}マスを塗りつぶしました。")

    def fill_region(self, start_x: int, start_y: int, target: str | None, replacement: str) -> int:
        pending = [(start_x, start_y)]
        filled = 0
        while pending:
            x, y = pending.pop()
            if x < 0 or y < 0 or x >= self.canvas_size or y >= self.canvas_size:
                continue
            if self.pixels[y][x] != target:
                continue
            self.pixels[y][x] = replacement
            filled += 1
            pending.extend(((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)))
        return filled

    @staticmethod
    def brush_cells(
        center_x: int, center_y: int, size: int, canvas_size: int
    ) -> list[tuple[int, int]]:
        """Return clipped cells covered by an odd-sized square brush."""
        size = max(1, int(size))
        if size % 2 == 0:
            size -= 1
        radius = size // 2
        return [
            (x, y)
            for y in range(max(0, center_y - radius), min(canvas_size, center_y + radius + 1))
            for x in range(max(0, center_x - radius), min(canvas_size, center_x + radius + 1))
        ]

    def paint_event(self, event: tk.Event, erase: bool) -> None:
        x, y = self.event_cell(event)
        if self.last_cell == (x, y):
            return
        self.last_cell = (x, y)
        value = None if erase else self.color
        for cell_x, cell_y in self.brush_cells(x, y, self.brush_size_var.get(), self.canvas_size):
            self.pixels[cell_y][cell_x] = value
            self.draw_editor_cell(cell_x, cell_y)

    def redraw_editor(self) -> None:
        self.draw_canvas.delete("all")
        extent = round(self.editor_extent())
        self.draw_canvas.configure(scrollregion=(0, 0, extent, extent))
        for y in range(self.canvas_size):
            for x in range(self.canvas_size):
                self.draw_editor_cell(x, y)

    def draw_editor_cell(self, x: int, y: int) -> None:
        tag = f"cell_{x}_{y}"
        self.draw_canvas.delete(tag)
        cell = self.editor_cell_size()
        x0, y0 = round(x * cell), round(y * cell)
        x1, y1 = round((x + 1) * cell), round((y + 1) * cell)
        value = self.pixels[y][x]
        fill = (
            value if value else (ui_theme.CHECKER_DARK if (x + y) % 2 else ui_theme.CHECKER_LIGHT)
        )
        outline = ui_theme.GRID_LINE if self.show_grid_var.get() and cell >= 6 else ""
        self.draw_canvas.create_rectangle(
            x0, y0, x1 + 1, y1 + 1, fill=fill, outline=outline, tags=tag
        )

    def source_image(self) -> Image.Image:
        return PIXEL_OBJECT_REPOSITORY.image_from_pixels(
            self.canvas_size,
            self.pixels,
        )

    def save_object_files(self, ask_overwrite: bool = True) -> tuple[Path, Path] | None:
        if not any(value is not None for row in self.pixels for value in row):
            messagebox.showwarning("空のキャンバス", "色を塗ってから保存してください。")
            return None
        png_path, source_path = PIXEL_OBJECT_REPOSITORY.paths_for(self.name_var.get())
        if ask_overwrite and png_path.exists():
            if not messagebox.askyesno("上書き", f"「{png_path.stem}」を上書きしますか？"):
                return None
        return PIXEL_OBJECT_REPOSITORY.save(
            self.name_var.get(),
            self.canvas_size,
            self.pixels,
        )

    def save_png(self) -> None:
        paths = self.save_object_files()
        if paths:
            self.refresh_library_list()
            self.status_var.set(f"1024×1024で保存しました: {paths[0].name}")

    def current_preview_image(self) -> Image.Image | None:
        if not any(value is not None for row in self.pixels for value in row):
            return None
        return self.source_image().resize((EXPORT_SIZE, EXPORT_SIZE), Image.Resampling.NEAREST)

    # {"責務": "配置物を重ねたプレビュー画像を描き直す",
    #  "処理": "配置物を1件ずつ描き、読めないものは飛ばし、下書きがあれば最後に重ねる",
    #  "引数": ["_args: Tkが渡す未使用の引数"],
    #  "戻り値": []}
    def redraw_preview(self, *_args) -> None:
        composite = self.preview_base.copy()
        selected = self.selected_placement
        for index, item in enumerate(self.placements):
            try:
                image_path = PROJECT_DIR / _as_text(item["image"])
                source = Image.open(image_path).convert("RGBA")
                x, y, width, height = preview_rect(
                    _as_int(item["x"]), _as_int(item["y"]), _as_int(item["width"]), source.size
                )
                sprite = source.resize((width, height), Image.Resampling.LANCZOS)
                if not bool(item.get("visible", True)):
                    alpha = sprite.getchannel("A").point(lambda value: round(value * 0.28))
                    sprite.putalpha(alpha)
                composite.alpha_composite(sprite, (x, y))
                if index == selected:
                    ImageDraw.Draw(composite).rectangle(
                        (x - 2, y - 2, x + width + 1, y + height + 1),
                        outline="#f3d66e",
                        width=2,
                    )
            except (KeyError, OSError, ValueError, TypeError):
                continue

        draft = self.current_preview_image()
        if draft is not None and selected is None:
            x, y, width, height = preview_rect(
                self.x_var.get(), self.y_var.get(), self.width_var.get(), draft.size
            )
            draft = draft.resize((width, height), Image.Resampling.LANCZOS)
            composite.alpha_composite(draft, (x, y))
            ImageDraw.Draw(composite).rectangle(
                (x - 2, y - 2, x + width + 1, y + height + 1),
                outline="#70d6d1",
                width=2,
            )

        self.preview_photo = ImageTk.PhotoImage(composite)
        self.preview_canvas.delete("all")
        self.preview_canvas.create_image(0, 0, image=self.preview_photo, anchor="nw")

    # {"責務": "プレビュー上の点が配置物の枠内にあるかを判定する",
    #  "処理": "画像サイズから枠を求めて範囲を確かめ、画像や値が読めなければ枠外とする",
    #  "引数": ["index: 配置物の番号", "preview_x: プレビュー上のX", "preview_y: プレビュー上のY"],
    #  "戻り値": ["枠内ならTrue、それ以外はFalse"]}
    def placement_contains(self, index: int, preview_x: int, preview_y: int) -> bool:
        """Whether a preview pixel lies inside the box the placement is drawn in."""
        item = self.placements[index]
        try:
            with Image.open(PROJECT_DIR / _as_text(item["image"])) as source:
                source_size = source.size
            left, top, width, height = preview_rect(
                _as_int(item["x"]), _as_int(item["y"]), _as_int(item["width"]), source_size
            )
            return left <= preview_x < left + width and top <= preview_y < top + height
        except (KeyError, OSError, TypeError, ValueError, ZeroDivisionError):
            return False

    # {"責務": "プレビュー上のマウス押下で配置物を選び、ドラッグの準備をする",
    #  "処理": "最前面から枠内の配置物を探し、見つかれば選択してドラッグのずれを記録する",
    #  "引数": ["event: Tkのマウスイベント"],
    #  "戻り値": []}
    def preview_press(self, event: tk.Event) -> None:
        game_x, game_y = preview_to_game(event.x, event.y)
        hit = next(
            (
                index
                for index in range(len(self.placements) - 1, -1, -1)
                if self.placement_contains(index, event.x, event.y)
            ),
            None,
        )
        if hit is not None:
            self.selected_placement = hit
            item = self.placements[hit]
            self.drag_offset = (_as_int(item["x"]) - game_x, _as_int(item["y"]) - game_y)
            self.dragging_placement = True
            self.placement_list.selection_clear(0, "end")
            self.placement_list.selection_set(hit)
            self.placement_list.see(hit)
            self.apply_selected_placement()
        elif self.selected_placement is not None:
            self.drag_offset = (0, 0)
            self.dragging_placement = True
            self.move_selected_to(game_x, game_y)
        else:
            self.x_var.set(game_x)
            self.y_var.set(game_y)
            self.redraw_preview()

    def preview_drag(self, event: tk.Event) -> None:
        if not self.dragging_placement or self.selected_placement is None:
            return
        # Add the grab offset before clamping so dragging past an edge keeps the
        # object against that edge; move_selected_to() clamps to the room.
        game_x, game_y = preview_to_game(event.x, event.y, clamp=False)
        self.move_selected_to(game_x + self.drag_offset[0], game_y + self.drag_offset[1])

    def preview_release(self, _event: tk.Event) -> None:
        if self.dragging_placement and self.selected_placement is not None:
            saved = self.save_placements()
            self.refresh_placement_list()
            self.placement_list.selection_set(self.selected_placement)
            if saved:
                self.status_var.set("ドラッグした位置を保存しました。")
        self.dragging_placement = False

    def move_selected_to(self, x: int, y: int) -> None:
        if self.selected_placement is None:
            return
        self.x_var.set(max(0, min(GAME_SIZE[0], x)))
        self.y_var.set(max(0, min(GAME_SIZE[1], y)))
        self.placements[self.selected_placement]["x"] = self.x_var.get()
        self.placements[self.selected_placement]["y"] = self.y_var.get()
        self.redraw_preview()

    def scale_changed(self, _value: str) -> None:
        self.width_label.configure(text=f"{self.width_var.get()} px")
        if self.selected_placement is not None:
            self.placements[self.selected_placement]["width"] = self.width_var.get()
        self.redraw_preview()

    def placement_tag(self, ignore_index: int | None = None) -> str | None:
        tag = normalize_tag(self.tag_var.get())
        if not tag:
            return ""
        for index, item in enumerate(self.placements):
            if index != ignore_index and normalize_tag(str(item.get("tag", ""))) == tag:
                messagebox.showerror(
                    "タグが重複しています",
                    f"タグ「{tag}」は別の配置で使われています。別のタグにしてください。",
                )
                return None
        return tag

    def add_to_habitat(self) -> None:
        tag = self.placement_tag()
        if tag is None:
            return
        paths = self.save_object_files()
        if not paths:
            return
        png_path, source_path = paths
        item = {
            "id": uuid.uuid4().hex[:10],
            "name": self.name_var.get().strip() or png_path.stem,
            "image": png_path.relative_to(PROJECT_DIR).as_posix(),
            "source": source_path.relative_to(PROJECT_DIR).as_posix(),
            "x": self.x_var.get(),
            "y": self.y_var.get(),
            "width": self.width_var.get(),
            "visible": self.visible_var.get(),
        }
        if tag:
            item["tag"] = tag
        self.placements.append(item)
        saved = self.save_placements()
        self.refresh_library_list()
        self.selected_placement = len(self.placements) - 1
        self.refresh_placement_list()
        self.placement_list.selection_set(self.selected_placement)
        self.redraw_preview()
        if saved:
            self.status_var.set(
                "住処に置きました。プレイテスト中のGodot版には自動で反映します（他は次回起動時）"
            )

    def update_placement(self) -> None:
        if self.selected_placement is None:
            messagebox.showinfo("選択", "一覧から更新するものを選んでください。")
            return
        tag = self.placement_tag(self.selected_placement)
        if tag is None:
            return
        item = self.placements[self.selected_placement]
        item["x"] = self.x_var.get()
        item["y"] = self.y_var.get()
        item["width"] = self.width_var.get()
        item["visible"] = self.visible_var.get()
        if tag:
            item["tag"] = tag
        else:
            item.pop("tag", None)
        saved = self.save_placements()
        self.refresh_placement_list()
        self.placement_list.selection_set(self.selected_placement)
        self.redraw_preview()
        if saved:
            self.status_var.set("位置と大きさを更新しました。")

    def delete_placement(self) -> None:
        if self.selected_placement is None:
            return
        item = self.placements[self.selected_placement]
        if not messagebox.askyesno(
            "住処から外す", f"「{item.get('name', 'オブジェクト')}」を外しますか？"
        ):
            return
        del self.placements[self.selected_placement]
        self.selected_placement = None
        saved = self.save_placements()
        self.refresh_placement_list()
        self.redraw_preview()
        if saved:
            self.status_var.set("住処から外しました。PNGはobjectsフォルダーに残ります。")

    def refresh_placement_list(self) -> None:
        self.placement_list.delete(0, "end")
        for item in self.placements:
            self.placement_list.insert(
                "end",
                f"{item.get('name', 'object')}  "
                f"{('#' + str(item.get('tag'))) if item.get('tag') else 'タグなし'}  "
                f"({item.get('x', 0)}, {item.get('y', 0)})  {item.get('width', 0)}px",
            )

    def refresh_library_list(self) -> None:
        extra_images = []
        for item in self.placements:
            try:
                path = (PROJECT_DIR / str(item["image"])).resolve()
                path.relative_to(PROJECT_DIR.resolve())
                extra_images.append(path)
            except (KeyError, OSError, ValueError):
                continue
        self.library_paths = PIXEL_OBJECT_REPOSITORY.library_images(extra_images)
        self.library_list.delete(0, "end")
        for image_path in self.library_paths:
            relative = image_path.relative_to(PROJECT_DIR).as_posix()
            existing = next(
                (item for item in self.placements if item.get("image") == relative),
                None,
            )
            self.library_list.insert(
                "end",
                str(existing.get("name"))
                if existing
                else BUILTIN_LIBRARY.get(image_path.stem, (image_path.stem, 64))[0],
            )

    def selected_library_path(self) -> Path | None:
        selection = self.library_list.curselection()
        if not selection:
            messagebox.showinfo("選択", "保存済みオブジェクトを選んでください。")
            return None
        return self.library_paths[int(selection[0])]

    # {"責務": "選んだライブラリの画像を配置物として追加する",
    #  "処理": "既存の例があれば幅と表示状態を引き継ぎ、なければ組み込みの幅を使う",
    #  "引数": [],
    #  "戻り値": []}
    def insert_library_object(self) -> None:
        image_path = self.selected_library_path()
        if image_path is None:
            return
        relative = image_path.relative_to(PROJECT_DIR).as_posix()
        example = next(
            (item for item in self.placements if item.get("image") == relative),
            None,
        )
        source_path = PIXEL_OBJECT_REPOSITORY.source_for_image(image_path)
        builtin_name, builtin_width = BUILTIN_LIBRARY.get(
            image_path.stem, (image_path.stem, self.width_var.get())
        )
        item = {
            "id": uuid.uuid4().hex[:10],
            "name": str(example.get("name")) if example else builtin_name,
            "image": relative,
            "x": self.x_var.get(),
            "y": self.y_var.get(),
            "width": _as_int(example.get("width", builtin_width)) if example else builtin_width,
            "visible": bool(example.get("visible", True)) if example else True,
        }
        if example and example.get("tag"):
            proposed_tag = normalize_tag(str(example["tag"]))
            used_tags = {normalize_tag(str(value.get("tag", ""))) for value in self.placements}
            if proposed_tag and proposed_tag not in used_tags:
                item["tag"] = proposed_tag
        if source_path.exists():
            item["source"] = source_path.relative_to(PROJECT_DIR).as_posix()
        self.placements.append(item)
        saved = self.save_placements()
        self.selected_placement = len(self.placements) - 1
        self.refresh_placement_list()
        self.placement_list.selection_set(self.selected_placement)
        self.apply_selected_placement()
        if saved:
            self.status_var.set("保存済み画像を新しく挿入しました。ドラッグで移動できます。")

    def load_library_object(self) -> None:
        image_path = self.selected_library_path()
        if image_path is None:
            return
        source_path = PIXEL_OBJECT_REPOSITORY.source_for_image(image_path)
        if not source_path.exists():
            messagebox.showinfo("編集データなし", "この画像にはマス目の編集データがありません。")
            return
        self.selected_placement = None
        self.placement_list.selection_clear(0, "end")
        self.name_var.set(BUILTIN_LIBRARY.get(image_path.stem, (image_path.stem, 64))[0])
        self.load_source({"source": source_path.relative_to(PROJECT_DIR).as_posix()})
        self.redraw_preview()
        self.status_var.set("保存済み画像を編集キャンバスへ読み込みました。")

    def select_placement(self, _event: tk.Event) -> None:
        selection = self.placement_list.curselection()
        if not selection:
            return
        self.selected_placement = int(selection[0])
        self.apply_selected_placement()

    # {"責務": "選択中の配置物の値を入力欄へ反映する",
    #  "処理": "座標・幅・タグを整数または文字列にして各入力欄へ設定する",
    #  "引数": [],
    #  "戻り値": []}
    def apply_selected_placement(self) -> None:
        if self.selected_placement is None:
            return
        item = self.placements[self.selected_placement]
        self.x_var.set(_as_int(item.get("x", 480)))
        self.y_var.set(_as_int(item.get("y", 330)))
        self.width_var.set(_as_int(item.get("width", 64)))
        self.tag_var.set(str(item.get("tag", "")))
        self.visible_var.set(bool(item.get("visible", True)))
        self.width_label.configure(text=f"{self.width_var.get()} px")
        self.name_var.set(str(item.get("name", "object")))
        self.load_source(item)
        self.redraw_preview()

    def load_source(self, item: dict) -> None:
        try:
            source_path = PROJECT_DIR / item["source"]
            size, pixels = PIXEL_OBJECT_REPOSITORY.load(source_path)
            self.canvas_size = size
            self.size_var.set(size)
            if size == 128 and self.zoom_var.get() < 200:
                self.zoom_var.set(200)
            self.pixels = pixels
            self.undo_stack.clear()
            self.redo_stack.clear()
            self.redraw_editor()
        except (KeyError, OSError, ValueError, TypeError):
            pass


def main() -> None:
    root = tk.Tk()
    ObjectEditor(root)
    root.mainloop()


if __name__ == "__main__":
    main()
