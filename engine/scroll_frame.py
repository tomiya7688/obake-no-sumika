"""A frame that scrolls when its window is too small for it (Issue #131).

Put the window's content in ``ScrollFrame.body``. While the window is big
enough the body fills it exactly as a plain frame would and no scroll bar is
shown; when it is shorter or narrower, the scroll bar appears (vertical, and
horizontal with Shift+wheel) so every control stays reachable at any size.
"""

from __future__ import annotations

import tkinter as tk
import weakref
from tkinter import ttk

# Widgets that scroll or change a value with the wheel themselves.
WHEEL_OWNERS = frozenset({"Listbox", "Text", "TCombobox", "TSpinbox", "TScale", "Scale"})
SHIFT_MASK = 0x1
CONTROL_MASK = 0x4
# 画面の高さから引く余白（タイトルバー・タスクバー・状態表示の分）
SCREEN_MARGIN = 160
# 開く時に画面の高さから引く分。タイトルバー約31px＋タスクバー約40px＋余裕。
WINDOW_MARGIN = 80
# 開く時に画面の幅から引く分。左右の枠（ウィンドウの縁）の合計。
BORDER_WIDTH = 16


# {
#   責務: [
#     ScrollFrame: ウィンドウが小さい時だけスクロールバーを出す枠。中身は body に置く
#   ]
#   フィールド: [
#     canvas: スクロールさせる描画面
#     scrollbar: 縦のスクロールバー
#     hscrollbar: 横のスクロールバー
#     body: 利用者が部品を置く中身の枠
#   ]
# }
class ScrollFrame(ttk.Frame):
    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0)
        self.scrollbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.hscrollbar = ttk.Scrollbar(self, orient="horizontal", command=self.canvas.xview)
        self.canvas.configure(yscrollcommand=self._set_yscroll, xscrollcommand=self._set_xscroll)
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self._shown = {"v": False, "h": False}
        self.body = ttk.Frame(self.canvas)
        self._window = self.canvas.create_window((0, 0), window=self.body, anchor="nw")
        self.body.bind("<Configure>", self._body_changed)
        self.canvas.bind("<Configure>", self._canvas_changed)
        # ウィンドウへは1回だけ束ねて、生きている枠へ振り分ける。枠ごとに束ねると画面を切り替えるたびに溜まる。
        self._wheel_window = _register_wheel_frame(self)
        self.bind("<Destroy>", self._on_destroy, add="+")

    # {
    #   責務: [
    #     scrollbar_visible: 縦のスクロールバーが今出ているかを返す
    #   ]
    #   処理: [
    #     1: 表示状態の記録の v を返す
    #   ]
    #   引数: []
    #   戻り値: [
    #     visible: 出ていれば True（bool）
    #   ]
    # }
    @property
    def scrollbar_visible(self) -> bool:
        return self._shown["v"]

    # {
    #   責務: [
    #     hscrollbar_visible: 横のスクロールバーが今出ているかを返す
    #   ]
    #   処理: [
    #     1: 表示状態の記録の h を返す
    #   ]
    #   引数: []
    #   戻り値: [
    #     visible: 出ていれば True（bool）
    #   ]
    # }
    @property
    def hscrollbar_visible(self) -> bool:
        return self._shown["h"]

    def _body_changed(self, _event: tk.Event) -> None:
        self._fit_body(self.canvas.winfo_width(), self.canvas.winfo_height())

    def _canvas_changed(self, event: tk.Event) -> None:
        self._fit_body(event.width, event.height)

    def _fit_body(self, canvas_width: int, canvas_height: int) -> None:
        # The body is at least as big as the window, so its rows keep expanding.
        width = max(self.body.winfo_reqwidth(), canvas_width)
        height = max(self.body.winfo_reqheight(), canvas_height)
        self.canvas.itemconfigure(self._window, width=width, height=height)
        self.canvas.configure(scrollregion=(0, 0, width, height))

    # {"責務": "スクロール範囲から必要な時だけスクロールバーを表示・非表示にする",
    #  "処理": "バーに範囲を渡し、全体が見えるなら隠し、見えないなら grid で表示する",
    #  "引数": ["key: 'v' または 'h'", "bar: 対象のバー", "first: 表示範囲の先頭(Tkは文字列で渡す)",
    #    "last: 表示範囲の末尾", "grid: 表示時の grid 指定"],
    #  "戻り値": []}
    def _toggle(
        self, key: str, bar: ttk.Scrollbar, first: float | str, last: float | str, **grid
    ) -> None:
        bar.set(first, last)
        needed = not (float(first) <= 0 and float(last) >= 1)
        if needed == self._shown[key]:
            return
        self._shown[key] = needed
        if needed:
            bar.grid(**grid)
        else:
            bar.grid_remove()

    # {"責務": "縦のスクロール範囲の変化を受けて縦バーを更新する",
    #  "処理": "_toggle に縦用の設定を渡す",
    #  "引数": ["first: 表示範囲の先頭", "last: 表示範囲の末尾"],
    #  "戻り値": []}
    def _set_yscroll(self, first: float | str, last: float | str) -> None:
        self._toggle("v", self.scrollbar, first, last, row=0, column=1, sticky="ns")

    # {"責務": "横のスクロール範囲の変化を受けて横バーを更新する",
    #  "処理": "_toggle に横用の設定を渡す",
    #  "引数": ["first: 表示範囲の先頭", "last: 表示範囲の末尾"],
    #  "戻り値": []}
    def _set_xscroll(self, first: float | str, last: float | str) -> None:
        self._toggle("h", self.hscrollbar, first, last, row=1, column=0, sticky="ew")

    # {"責務": "ウィンドウ上のマウスホイールで、このフレームを縦または横にスクロールする",
    #  "処理": "リストなど自前で回すウィジェットとCtrl+ホイールは除外し、Shiftで横、通常で縦に動かす",
    #  "引数": ["event: ホイールまたはボタン4/5のイベント"],
    #  "戻り値": []}
    # {
    #   "責務": "枠が消えた時に、ウィンドウの振り分け先から外す",
    #   "処理": "自分自身の破棄イベントだけを受け、生きている枠の一覧から自分を取り除く",
    #   "引数": {"event": "破棄のイベント"},
    #   "戻り値": []
    # }
    def _on_destroy(self, event: tk.Event) -> None:
        if event.widget is not self:
            return
        frames = _WHEEL_FRAMES.get(self._wheel_window) if self._wheel_window is not None else None
        if frames is not None and self in frames:
            frames.remove(self)

    def _on_wheel(self, event: tk.Event) -> None:
        # Tk は widget を名前で返す場合があるため、型を広げてから確認する。
        widget: object = event.widget
        if not isinstance(widget, tk.Misc):
            return
        try:
            if not self.winfo_exists():
                return  # the frame is gone but the window's binding is still there
            # Tk はボタンやキーの状態を整数で渡す。整数にできない値は従来どおり例外になる。
            state = int(event.state)
            if widget.winfo_class() in WHEEL_OWNERS or state & CONTROL_MASK:
                return  # a list, text box or Ctrl+wheel zoom keeps its own wheel
        except tk.TclError:
            return
        number = getattr(event, "num", 0)
        up = number == 4 if number in (4, 5) else event.delta > 0
        step = -1 if up else 1
        if state & SHIFT_MASK and self.hscrollbar_visible:
            self.canvas.xview_scroll(step, "units")
        elif self.scrollbar_visible:
            self.canvas.yview_scroll(step, "units")


# {"責務": "ScrollFrame の要求サイズを中身に合わせ、ウィンドウが中身の大きさで開くようにする",
#  "処理": "中身の要求サイズを調べ、画面に入る高さまでを描画面の要求サイズにする。超える分はスクロールで届く。中身を作り終えた後に呼ぶ",
#  "引数": ["scroll: 中身を置き終えた ScrollFrame"],
#  "戻り値": []}
def fit_to_body(scroll: ScrollFrame) -> None:
    scroll.update_idletasks()
    limit = scroll.winfo_screenheight() - SCREEN_MARGIN
    scroll.canvas.configure(
        width=scroll.body.winfo_reqwidth(), height=min(scroll.body.winfo_reqheight(), limit)
    )


# {"責務": "窓を画面に収まる大きさと位置で開くための geometry 文字列を計算する（Tk に触れない純粋な計算）",
#  "処理": "高さと幅を最小サイズと画面の余白の内に収める。画面に余裕があれば位置を OS に任せ、余裕がなければ上端に寄せて左右中央に置く",
#  "引数": ["width: 希望の幅(px)", "height: 希望の高さ(px)", "min_width: 最小の幅(px)", "min_height: 最小の高さ(px)", "screen_width: 画面の幅(px)", "screen_height: 画面の高さ(px)"],
#  "戻り値": ["geometry: Tk の geometry 文字列（'幅x高さ' または '幅x高さ+x+y'）"]}
def opening_geometry(
    width: int,
    height: int,
    min_width: int,
    min_height: int,
    screen_width: int,
    screen_height: int,
) -> str:
    # 高さは画面の余白の内に収め、最小の高さより小さくはしない（画面が小さい時は最小を優先）
    fit_height = max(min_height, min(height, screen_height - WINDOW_MARGIN))
    fit_width = max(min_width, min(width, screen_width - BORDER_WIDTH))
    # 画面に余裕があれば、従来どおり位置は OS に任せる
    if height <= screen_height - SCREEN_MARGIN and width <= screen_width - BORDER_WIDTH:
        return f"{fit_width}x{fit_height}"
    # 余裕がなければ上端に寄せ、左右中央に置く（下がはみ出さないようにする）
    x = max(0, (screen_width - fit_width - BORDER_WIDTH) // 2)
    return f"{fit_width}x{fit_height}+{x}+0"


# {"責務": "窓を画面に収まる大きさと位置で開く",
#  "処理": "窓の最小サイズと画面の大きさを読み、opening_geometry の結果を geometry へ渡す。minsize を設定した後に呼ぶ",
#  "引数": ["window: 開く窓（Tk root または Toplevel）", "width: 希望の幅(px)", "height: 希望の高さ(px)"],
#  "戻り値": []}
def open_within_screen(window: tk.Tk | tk.Toplevel, width: int, height: int) -> None:
    min_width, min_height = window.minsize()
    window.geometry(
        opening_geometry(
            width,
            height,
            min_width,
            min_height,
            window.winfo_screenwidth(),
            window.winfo_screenheight(),
        )
    )


# 枠の一覧を、ウィンドウ（トップレベル）ごとに持つ。ウィンドウが消えると一覧も消える
_WHEEL_FRAMES: weakref.WeakKeyDictionary[tk.Misc, list[ScrollFrame]] = weakref.WeakKeyDictionary()
# ホイールとして扱うイベント（X11 はボタン4と5）
WHEEL_SEQUENCES = ("<MouseWheel>", "<Button-4>", "<Button-5>")


# {
#   "責務": "枠をウィンドウのホイール振り分け先に加える。ウィンドウへの束ねは最初の1回だけ行う",
#   "処理": [
#     "1: 枠のウィンドウ（トップレベル）の一覧を引く",
#     "2: 一覧が無ければ作り、ホイールの束ねを1回だけ付ける",
#     "3: 枠を一覧の末尾に加える（末尾が最後に作った枠）"
#   ],
#   "引数": {"frame": "振り分け先に加える ScrollFrame"},
#   "戻り値": "枠のウィンドウ（トップレベル）",
#   "副作用": "ウィンドウにホイールの束ねを付ける（初回のみ）"
# }
def _register_wheel_frame(frame: ScrollFrame) -> tk.Misc:
    """Bind the wheel once per window; the newest live frame receives the events."""
    window = frame.winfo_toplevel()
    frames = _WHEEL_FRAMES.get(window)
    if frames is None:
        frames = []
        _WHEEL_FRAMES[window] = frames
        for sequence in WHEEL_SEQUENCES:
            window.bind(sequence, _dispatch_wheel, add="+")
    frames.append(frame)
    return window


# {
#   "責務": "ウィンドウで起きたホイールのイベントを、最後に作られた生きている枠へ渡す",
#   "処理": "イベントの部品のウィンドウを調べ、その枠の一覧の末尾の枠の _on_wheel を呼ぶ。一覧が無ければ何もしない",
#   "引数": {"event": "ホイールまたはボタン4/5のイベント"},
#   "戻り値": []
# }
def _dispatch_wheel(event: tk.Event) -> None:
    """Route one wheel event to the frame shown now, ignoring frames already destroyed."""
    widget: object = event.widget
    if not isinstance(widget, tk.Misc):
        return
    try:
        frames = _WHEEL_FRAMES.get(widget.winfo_toplevel())
    except tk.TclError:
        return
    if frames:
        frames[-1]._on_wheel(event)
