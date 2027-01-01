"""A frame that scrolls when its window is too small for it (Issue #131).

Put the window's content in ``ScrollFrame.body``. While the window is big
enough the body fills it exactly as a plain frame would and no scroll bar is
shown; when it is shorter or narrower, the scroll bar appears (vertical, and
horizontal with Shift+wheel) so every control stays reachable at any size.
"""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk

# Widgets that scroll or change a value with the wheel themselves.
WHEEL_OWNERS = frozenset({"Listbox", "Text", "TCombobox", "TSpinbox", "TScale", "Scale"})
SHIFT_MASK = 0x1
CONTROL_MASK = 0x4
# 画面の高さから引く余白（タイトルバー・タスクバー・状態表示の分）
SCREEN_MARGIN = 160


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
        # Bind on this window only (not bind_all): every widget in it passes through
        # its toplevel, other windows are untouched, and nothing outlives the window.
        # X11 reports the wheel as buttons 4 and 5 instead of <MouseWheel>.
        window = self.winfo_toplevel()
        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            window.bind(sequence, self._on_wheel, add="+")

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
