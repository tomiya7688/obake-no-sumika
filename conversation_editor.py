"""Step-based editor for conversations.json."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import messagebox, ttk

from engine import ui_theme
from engine.character_repository import CharacterRepository
from engine.conversation_repository import ConversationRepository
from engine.event_repository import EventRepository
from engine.placement_repository import PlacementRepository
from engine.playtest_ui import PlaytestLauncher
from engine.room_repository import RoomRepository
from engine.scroll_frame import open_within_screen

PROJECT_DIR = Path(__file__).resolve().parent
DECK_PATH = PROJECT_DIR / "conversations.json"
PLACEMENTS_PATH = PROJECT_DIR / "placed_objects.json"
CHARACTER_PATH = PROJECT_DIR / "characters.json"
EVENT_PATH = PROJECT_DIR / "events.json"
ROOM_PATH = PROJECT_DIR / "room.json"
ROOM = RoomRepository(ROOM_PATH).load()
CHARACTERS = CharacterRepository(
    PROJECT_DIR,
    CHARACTER_PATH,
    (ROOM.width, ROOM.height),
).load()
EVENT_REPOSITORY = EventRepository(EVENT_PATH)
EVENTS = EVENT_REPOSITORY.load()
PLACEMENT_REPOSITORY = PlacementRepository(
    PROJECT_DIR,
    PLACEMENTS_PATH,
    (ROOM.width, ROOM.height),
)
EVENT_REPOSITORY.validate_required_tags(EVENTS, PLACEMENT_REPOSITORY.tags())

STEP_LABELS = {
    "say": "セリフ",
    "move": "タグへ移動",
    "take": "タグの物を取り出す",
    "eat": "タグの物を食べる",
    "put": "タグの物をしまう",
    "event": "既存イベント（ここで会話終了）",
}
STEP_VALUES = {label: value for value, label in STEP_LABELS.items()}
BOTH_ACTOR = "both"


def actor_labels(characters) -> dict[str, str]:
    """Label every loaded character; offer the shared actor only for 2+ ghosts."""
    labels = {definition.id: definition.display_name for definition in characters}
    if len(labels) >= 2:
        labels[BOTH_ACTOR] = "ふたり" if len(labels) == 2 else "全員"
    return labels


SPEAKER_IDS = tuple(definition.id for definition in CHARACTERS)
DEFAULT_SPEAKER = SPEAKER_IDS[0] if SPEAKER_IDS else ""
ACTOR_LABELS = actor_labels(CHARACTERS)
ACTOR_VALUES = {label: value for value, label in ACTOR_LABELS.items()}
EVENT_LABELS = {definition.id: definition.label for definition in EVENTS}
EVENT_VALUES = {label: value for value, label in EVENT_LABELS.items()}
DEFAULT_EVENT = next(iter(EVENT_LABELS), "")
CONVERSATION_REPOSITORY = ConversationRepository(
    DECK_PATH,
    SPEAKER_IDS,
    tuple(ACTOR_LABELS),
    tuple(EVENT_LABELS),
)


# {"責務": "JSONから読んだ値を整数として取り出す",
#  "処理": "int・float・str だけを int に変換し、それ以外は TypeError にする",
#  "引数": ["value: 読み取る値"],
#  "戻り値": ["変換した整数"]}
def _as_int(value: object) -> int:
    if isinstance(value, (int, float, str)):
        return int(value)
    raise TypeError(f"expected a number, got {type(value).__name__}")


# {"責務": "会話1件の手順一覧を、編集で書き換えられる同じリストとして取り出す",
#  "処理": "steps が list であることを確かめ、コピーせずにそのリストを返す",
#  "引数": ["conversation: 会話1件の辞書"],
#  "戻り値": ["手順のリスト（元のリストそのもの）"]}
def _steps_of(conversation: dict[str, object]) -> list[dict[str, str]]:
    steps = conversation["steps"]
    if not isinstance(steps, list):
        raise TypeError("steps must be a list")
    return steps


class ConversationEditor:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("おばけの住処・会話エディタ")
        self.root.minsize(960, 560)
        # 小さい画面では画面に収めて上端に置く（最小サイズを設定した後に開く）
        open_within_screen(self.root, 1180, 680)
        ui_theme.apply(self.root)
        self.data = CONVERSATION_REPOSITORY.load_editable()
        self.load_problems = CONVERSATION_REPOSITORY.load_problems()
        self.tags = PLACEMENT_REPOSITORY.tags()
        self.current_conversation: int | None = None
        self.current_step: int | None = None
        self.loading_fields = False

        self.step_type_var = tk.StringVar(value=STEP_LABELS["say"])
        self.actor_var = tk.StringVar(value=ACTOR_LABELS.get(DEFAULT_SPEAKER, ""))
        self.tag_var = tk.StringVar(value=self.tags[0] if self.tags else "")
        self.event_var = tk.StringVar(value=EVENT_LABELS.get(DEFAULT_EVENT, ""))
        self.weight_var = tk.IntVar(value=1)
        self.status_var = tk.StringVar(value="発言や動作を上から順に実行します")
        self._playtest = PlaytestLauncher(self.root, PROJECT_DIR, self.status_var)

        self.build_ui()
        self.refresh_conversations(0 if self.data else None)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        if self.load_problems:
            self.status_var.set("読込エラーがあります。保存すると該当部分は破棄されます")
            messagebox.showwarning("読込エラー", self.problem_text())

    def build_ui(self) -> None:
        outer = ttk.Frame(self.root, padding=12)
        outer.pack(fill="both", expand=True)
        outer.columnconfigure(0, weight=2)
        outer.columnconfigure(1, weight=3)
        outer.columnconfigure(2, weight=4)
        outer.rowconfigure(0, weight=1)

        conversations = ttk.LabelFrame(outer, text="会話デッキ", padding=8)
        conversations.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        conversations.columnconfigure(0, weight=1)
        conversations.rowconfigure(0, weight=1)
        self.conversation_list = tk.Listbox(conversations, exportselection=False)
        self.conversation_list.grid(row=0, column=0, sticky="nsew")
        self.conversation_list.bind("<<ListboxSelect>>", self.select_conversation)
        conversation_buttons = ttk.Frame(conversations)
        conversation_buttons.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        for label, command in (
            ("会話追加", self.add_conversation),
            ("削除", self.delete_conversation),
            ("↑", lambda: self.move_conversation(-1)),
            ("↓", lambda: self.move_conversation(1)),
        ):
            ttk.Button(conversation_buttons, text=label, command=command).pack(
                side="left", padx=(0, 4)
            )
        weight_frame = ttk.Frame(conversations)
        weight_frame.grid(row=2, column=0, sticky="ew", pady=(10, 0))
        ttk.Label(weight_frame, text="発生の重み").pack(side="left")
        self.weight_spinbox = ttk.Spinbox(
            weight_frame,
            from_=1,
            to=999,
            textvariable=self.weight_var,
            width=7,
            command=self.on_weight_edit,
        )
        self.weight_spinbox.pack(side="left", padx=(6, 0))
        self.weight_spinbox.bind("<KeyRelease>", self.on_weight_edit)
        self.weight_spinbox.bind("<FocusOut>", self.on_weight_edit)
        ttk.Label(
            weight_frame,
            text="大きいほど選ばれやすい",
            style=ui_theme.MUTED_LABEL,
        ).pack(side="left", padx=(7, 0))

        steps = ttk.LabelFrame(outer, text="この会話の順番", padding=8)
        steps.grid(row=0, column=1, sticky="nsew", padx=(0, 8))
        steps.columnconfigure(0, weight=1)
        steps.rowconfigure(0, weight=1)
        self.step_list = tk.Listbox(steps, exportselection=False)
        self.step_list.grid(row=0, column=0, sticky="nsew")
        self.step_list.bind("<<ListboxSelect>>", self.select_step)
        step_buttons = ttk.Frame(steps)
        step_buttons.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        for label, command in (
            ("手順追加", self.add_step),
            ("削除", self.delete_step),
            ("↑", lambda: self.move_step(-1)),
            ("↓", lambda: self.move_step(1)),
        ):
            ttk.Button(step_buttons, text=label, command=command).pack(side="left", padx=(0, 4))
        fields = ttk.LabelFrame(outer, text="選択した手順を編集", padding=12)
        fields.grid(row=0, column=2, sticky="nsew")
        fields.columnconfigure(0, weight=1)
        fields.rowconfigure(5, weight=1)

        ttk.Label(fields, text="手順の種類").grid(row=0, column=0, sticky="w")
        self.type_combo = ttk.Combobox(
            fields, state="readonly", textvariable=self.step_type_var, values=list(STEP_VALUES)
        )
        self.type_combo.grid(row=1, column=0, sticky="ew", pady=(3, 10))
        self.type_combo.bind("<<ComboboxSelected>>", self.on_type_changed)

        ttk.Label(fields, text="話す／動くおばけ").grid(row=2, column=0, sticky="w")
        self.actor_combo = ttk.Combobox(
            fields, state="readonly", textvariable=self.actor_var, values=list(ACTOR_VALUES)
        )
        self.actor_combo.grid(row=3, column=0, sticky="ew", pady=(3, 10))
        self.actor_combo.bind("<<ComboboxSelected>>", self.on_edit)

        ttk.Label(fields, text="セリフ").grid(row=4, column=0, sticky="w")
        self.text = tk.Text(fields, height=7, wrap="word", font=("Yu Gothic UI", 12))
        self.text.grid(row=5, column=0, sticky="nsew", pady=(3, 10))
        self.text.bind("<KeyRelease>", self.on_edit)

        ttk.Label(fields, text="オブジェクトのタグ").grid(row=6, column=0, sticky="w")
        self.tag_combo = ttk.Combobox(fields, textvariable=self.tag_var, values=self.tags)
        self.tag_combo.grid(row=7, column=0, sticky="ew", pady=(3, 4))
        self.tag_combo.bind("<<ComboboxSelected>>", self.on_edit)
        self.tag_combo.bind("<KeyRelease>", self.on_edit)
        ttk.Label(
            fields,
            text="タグはオブジェクトエディタで設定します。取り出す＝表示、しまう＝非表示です。",
            style=ui_theme.MUTED_LABEL,
            wraplength=420,
        ).grid(row=8, column=0, sticky="w", pady=(0, 10))

        ttk.Label(fields, text="既存イベント").grid(row=9, column=0, sticky="w")
        self.event_combo = ttk.Combobox(
            fields, state="readonly", textvariable=self.event_var, values=list(EVENT_VALUES)
        )
        self.event_combo.grid(row=10, column=0, sticky="ew", pady=(3, 10))
        self.event_combo.bind("<<ComboboxSelected>>", self.on_edit)

        footer = ttk.Frame(fields)
        footer.grid(row=11, column=0, sticky="ew")
        # The save button is packed first so a long status message after saving
        # can never squeeze it out of the footer.
        ttk.Button(footer, text="JSONへ保存", command=self.save).pack(side="right")
        ttk.Button(footer, text="保存してテスト", command=self.save_and_playtest).pack(
            side="right", padx=(0, 6)
        )
        ttk.Label(footer, textvariable=self.status_var, style=ui_theme.STATUS_LABEL).pack(
            side="left"
        )
        self.update_field_states()
        # Reserve what the button rows actually need, which depends on the
        # platform font, so no button is ever cut off (Issue #133). Only the
        # text area shrinks when the window does.
        self.root.update_idletasks()
        left = conversations.winfo_reqwidth() + 8
        middle = steps.winfo_reqwidth() + 8
        right = max(320, footer.winfo_reqwidth() + 40)
        outer.columnconfigure(0, minsize=left)
        outer.columnconfigure(1, minsize=middle)
        outer.columnconfigure(2, minsize=right)
        needed = 24 + left + middle + right
        self.root.minsize(max(960, needed), 560)
        if needed > 1180:
            open_within_screen(self.root, needed, 680)

    def conversation_label(self, item: dict) -> str:
        parts = [self.step_label(step) for step in item["steps"][:2]]
        suffix = " …" if len(item["steps"]) > 2 else ""
        return f"重み{item.get('weight', 1)}｜" + " → ".join(parts) + suffix

    @staticmethod
    def step_label(step: dict[str, str]) -> str:
        kind = step["type"]
        if kind == "say":
            return f"{ACTOR_LABELS[step['speaker']]}「{step['text']}」"
        if kind in ("move", "take", "put", "eat"):
            return f"{ACTOR_LABELS[step['actor']]}：{STEP_LABELS[kind]} #{step['tag']}"
        return f"イベント：{EVENT_LABELS[step['event']]}"

    def refresh_conversations(self, selected: int | None = None) -> None:
        self.conversation_list.delete(0, "end")
        for item in self.data:
            self.conversation_list.insert("end", self.conversation_label(item))
        if selected is not None and self.data:
            selected = max(0, min(selected, len(self.data) - 1))
            self.conversation_list.selection_set(selected)
            self.show_conversation(selected)
        else:
            self.current_conversation = None
            self.current_step = None
            self.step_list.delete(0, "end")

    # {"責務": "選んだ会話の重みと手順一覧を画面へ表示する",
    #  "処理": "重みを入力欄へ入れ、手順一覧を作り直し、選択位置の手順を表示する",
    #  "引数": ["index: 会話の番号", "selected_step: 選ぶ手順の番号"],
    #  "戻り値": []}
    def show_conversation(self, index: int, selected_step: int = 0) -> None:
        self.current_conversation = index
        self.loading_fields = True
        self.weight_var.set(_as_int(self.data[index].get("weight", 1)))
        self.loading_fields = False
        self.step_list.delete(0, "end")
        steps = _steps_of(self.data[index])
        for step in steps:
            self.step_list.insert("end", self.step_label(step))
        if steps:
            selected_step = max(0, min(selected_step, len(steps) - 1))
            self.step_list.selection_set(selected_step)
            self.show_step(selected_step)

    # {"責務": "選んだ手順の内容を入力欄へ表示する",
    #  "処理": "手順の種類・話者・本文・対象・イベントを各入力欄へ設定する",
    #  "引数": ["index: 手順の番号"],
    #  "戻り値": []}
    def show_step(self, index: int) -> None:
        if self.current_conversation is None:
            return
        step = _steps_of(self.data[self.current_conversation])[index]
        self.current_step = index
        self.loading_fields = True
        self.step_type_var.set(STEP_LABELS[step["type"]])
        actor = step.get("speaker", step.get("actor", DEFAULT_SPEAKER))
        self.actor_var.set(ACTOR_LABELS.get(actor, ACTOR_LABELS.get(DEFAULT_SPEAKER, "")))
        # A disabled Text ignores delete/insert; the previous step (event/move)
        # may have disabled it, which would blank this step on the next commit.
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("1.0", step.get("text", ""))
        self.tag_var.set(step.get("tag", self.tags[0] if self.tags else ""))
        self.event_var.set(
            EVENT_LABELS.get(step.get("event", DEFAULT_EVENT), EVENT_LABELS.get(DEFAULT_EVENT, ""))
        )
        self.loading_fields = False
        self.update_field_states()

    def update_field_states(self) -> None:
        kind = STEP_VALUES.get(self.step_type_var.get(), "say")
        self.actor_combo.configure(state="readonly" if kind != "event" else "disabled")
        self.text.configure(state="normal" if kind == "say" else "disabled")
        self.tag_combo.configure(
            state="normal" if kind in ("move", "take", "put", "eat") else "disabled"
        )
        self.event_combo.configure(state="readonly" if kind == "event" else "disabled")

    def build_current_step(self) -> dict[str, str]:
        kind = STEP_VALUES.get(self.step_type_var.get(), "say")
        actor = ACTOR_VALUES.get(self.actor_var.get(), DEFAULT_SPEAKER)
        if kind == "say":
            if actor == BOTH_ACTOR:
                actor = DEFAULT_SPEAKER
            return {"type": "say", "speaker": actor, "text": self.text.get("1.0", "end-1c").strip()}
        if kind in ("move", "take", "put", "eat"):
            return {"type": kind, "actor": actor, "tag": self.tag_var.get().strip()}
        return {"type": "event", "event": EVENT_VALUES.get(self.event_var.get(), DEFAULT_EVENT)}

    # {"責務": "入力欄の内容を、選んでいる手順へ書き戻す",
    #  "処理": "表示の更新中や選択がない時は何もせず、それ以外は手順のリストの同じ位置を置き換える",
    #  "引数": [],
    #  "戻り値": []}
    def commit_step(self) -> None:
        if self.loading_fields or self.current_conversation is None or self.current_step is None:
            return
        _steps_of(self.data[self.current_conversation])[self.current_step] = (
            self.build_current_step()
        )

    def select_conversation(self, _event: object = None) -> None:
        selection = self.conversation_list.curselection()
        if not selection:
            return
        index = int(selection[0])
        if index != self.current_conversation:
            self.commit_step()
            self.show_conversation(index)

    def select_step(self, _event: object = None) -> None:
        selection = self.step_list.curselection()
        if not selection:
            return
        index = int(selection[0])
        if index != self.current_step:
            self.commit_step()
            self.show_step(index)

    def on_type_changed(self, _event: object = None) -> None:
        self.update_field_states()
        self.on_edit()

    # {"責務": "入力欄の変更を手順と一覧の表示へ反映する",
    #  "処理": "手順を書き戻し、その手順と会話の一覧の表示を更新して未保存の印を出す",
    #  "引数": ["_event: Tkのイベント（未使用）"],
    #  "戻り値": []}
    def on_edit(self, _event: object = None) -> None:
        if self.loading_fields or self.current_conversation is None or self.current_step is None:
            return
        self.commit_step()
        step = _steps_of(self.data[self.current_conversation])[self.current_step]
        self.step_list.delete(self.current_step)
        self.step_list.insert(self.current_step, self.step_label(step))
        self.step_list.selection_set(self.current_step)
        self.conversation_list.delete(self.current_conversation)
        self.conversation_list.insert(
            self.current_conversation, self.conversation_label(self.data[self.current_conversation])
        )
        self.conversation_list.selection_set(self.current_conversation)
        self.status_var.set("未保存の変更があります")

    def on_weight_edit(self, _event: object = None) -> None:
        if self.loading_fields or self.current_conversation is None:
            return
        try:
            weight = max(1, min(999, int(self.weight_var.get())))
        except (tk.TclError, TypeError, ValueError):
            return
        self.weight_var.set(weight)
        self.data[self.current_conversation]["weight"] = weight
        self.conversation_list.delete(self.current_conversation)
        self.conversation_list.insert(
            self.current_conversation,
            self.conversation_label(self.data[self.current_conversation]),
        )
        self.conversation_list.selection_set(self.current_conversation)
        self.status_var.set("未保存の変更があります")

    def add_conversation(self) -> None:
        self.commit_step()
        self.data.append(
            {
                "weight": 1,
                "steps": [
                    {"type": "say", "speaker": speaker, "text": "新しいセリフ"}
                    for speaker in SPEAKER_IDS[:2]
                ],
            }
        )
        self.refresh_conversations(len(self.data) - 1)
        self.status_var.set("未保存の変更があります")

    def delete_conversation(self) -> None:
        if self.current_conversation is None:
            return
        if not messagebox.askyesno("削除", "この会話を削除しますか？"):
            return
        index = self.current_conversation
        del self.data[index]
        self.refresh_conversations(min(index, len(self.data) - 1) if self.data else None)
        self.status_var.set("未保存の変更があります")

    def move_conversation(self, amount: int) -> None:
        if self.current_conversation is None:
            return
        self.commit_step()
        destination = self.current_conversation + amount
        if not 0 <= destination < len(self.data):
            return
        self.data[self.current_conversation], self.data[destination] = (
            self.data[destination],
            self.data[self.current_conversation],
        )
        self.refresh_conversations(destination)
        self.status_var.set("未保存の変更があります")

    # {"責務": "選んでいる会話に、言葉の手順を1件追加する",
    #  "処理": "選択中の次の位置に台詞を挿入し、その位置を表示する",
    #  "引数": [],
    #  "戻り値": []}
    def add_step(self) -> None:
        if self.current_conversation is None:
            return
        self.commit_step()
        steps = _steps_of(self.data[self.current_conversation])
        insert_at = len(steps) if self.current_step is None else self.current_step + 1
        steps.insert(insert_at, {"type": "say", "speaker": DEFAULT_SPEAKER, "text": "つづき"})
        self.show_conversation(self.current_conversation, insert_at)
        self.status_var.set("未保存の変更があります")

    # {"責務": "選んでいる手順を削除する",
    #  "処理": "手順が1件だけの時は案内を出して削除せず、それ以外は削除して近い位置を表示する",
    #  "引数": [],
    #  "戻り値": []}
    def delete_step(self) -> None:
        if self.current_conversation is None or self.current_step is None:
            return
        steps = _steps_of(self.data[self.current_conversation])
        if len(steps) <= 1:
            messagebox.showinfo("削除できません", "会話には手順を1つ以上残してください。")
            return
        index = self.current_step
        del steps[index]
        self.show_conversation(self.current_conversation, min(index, len(steps) - 1))
        self.status_var.set("未保存の変更があります")

    # {"責務": "選んでいる手順を前後へ入れ替える",
    #  "処理": "移動先が範囲内なら2件を入れ替えて表示し直す",
    #  "引数": ["amount: 移動量（-1は前、1は後）"],
    #  "戻り値": []}
    def move_step(self, amount: int) -> None:
        if self.current_conversation is None or self.current_step is None:
            return
        self.commit_step()
        steps = _steps_of(self.data[self.current_conversation])
        destination = self.current_step + amount
        if not 0 <= destination < len(steps):
            return
        steps[self.current_step], steps[destination] = steps[destination], steps[self.current_step]
        self.show_conversation(self.current_conversation, destination)
        self.status_var.set("未保存の変更があります")

    def problem_text(self) -> str:
        shown = self.load_problems[:10]
        more = len(self.load_problems) - len(shown)
        lines = ["conversations.json に読み込めない部分があります:", *shown]
        if more > 0:
            lines.append(f"ほか{more}件")
        return "\n".join(lines)

    def save(self) -> bool:
        self.commit_step()
        if self.load_problems and not messagebox.askyesno(
            "読込エラーを破棄して保存",
            self.problem_text() + "\n\n保存するとこれらは失われます。破棄して保存しますか？",
        ):
            return False
        try:
            CONVERSATION_REPOSITORY.save_editable(self.data)
        except (OSError, ValueError) as exc:
            messagebox.showerror("保存できません", str(exc))
            return False
        self.data = CONVERSATION_REPOSITORY.load_editable()
        self.load_problems = []
        self.refresh_conversations(self.current_conversation)
        self.status_var.set(
            "保存しました。プレイテスト中のGodot版には自動で反映します（他は次回起動時）"
        )
        return True

    def save_and_playtest(self) -> None:
        """保存に成功したときだけ、検証してゲームを起動する（共通のプレイテスト導線）。"""
        self._playtest.save_and_playtest(self.save)

    def on_close(self) -> None:
        answer = messagebox.askyesnocancel("終了", "変更を保存して終了しますか？")
        if answer is None:
            return
        if answer and not self.save():
            return
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    ConversationEditor(root)
    root.mainloop()


if __name__ == "__main__":
    main()
