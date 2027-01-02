"""利用者ごとの設定（最近のプロジェクトと Godot の場所）を読み書きする。

保存先は利用者のフォルダーで、プロジェクトのフォルダーには書かない。
"""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .atomic_write import write_text_atomic
from .file_lock import exclusive_lock

# 保存先を差し替える環境変数（テストは一時フォルダーを指定する）
SETTINGS_ENV = "OBAKE_ENGINE_SETTINGS"
SCHEMA_VERSION = 1
MAX_RECENT_PROJECTS = 5


# {
#   "責務": "利用者設定の値を持つ。読み書きは SettingsStore が行う",
#   "フィールド": [
#     "recent_projects: 最近開いた定義ファイルの絶対パス（新しい順、同じパスは1つ、最大5件）",
#     "godot_path: 利用者が指定した Godot 実行ファイルの絶対パス（None なら自動検出）"
#   ]
# }
@dataclass(frozen=True)
class UserSettings:
    """Values for one user. The defaults are used when the file is missing or broken."""

    recent_projects: tuple[str, ...] = ()
    godot_path: str | None = None

    # {
    #   "責務": "指定の定義を最近のプロジェクトの先頭に入れた設定を作る",
    #   "処理": "同じパス（Windows は大文字小文字を区別しない）を外して先頭に置き、最大件数で切る",
    #   "引数": {"manifest_path": "開けた定義ファイルの絶対パス"},
    #   "戻り値": "更新した UserSettings（元の値は変えない）"
    # }
    def remember_project(self, manifest_path: Path) -> UserSettings:
        """Put the opened definition first and keep at most MAX_RECENT_PROJECTS entries."""
        text = str(manifest_path)
        key = _key(text)
        rest = tuple(item for item in self.recent_projects if _key(item) != key)
        return UserSettings(
            recent_projects=((text,) + rest)[:MAX_RECENT_PROJECTS],
            godot_path=self.godot_path,
        )

    # {
    #   "責務": "指定の定義を最近のプロジェクトの一覧から外した設定を作る",
    #   "処理": "同じパスの項目を一覧から取り除く。プロジェクトのファイルには触れない",
    #   "引数": {"path_text": "一覧から外す定義ファイルのパスの文字列"},
    #   "戻り値": "更新した UserSettings（元の値は変えない）"
    # }
    def forget_project(self, path_text: str) -> UserSettings:
        """Remove one entry from the recent list without touching the project files."""
        key = _key(path_text)
        return UserSettings(
            recent_projects=tuple(item for item in self.recent_projects if _key(item) != key),
            godot_path=self.godot_path,
        )

    # {
    #   "責務": "Godot の指定を変えた設定を作る",
    #   "処理": "godot_path だけを置き換える。None にすると自動検出へ戻る",
    #   "引数": {"godot_path": "指定する Godot 実行ファイルの絶対パス（None で自動検出）"},
    #   "戻り値": "更新した UserSettings（元の値は変えない）"
    # }
    def with_godot_path(self, godot_path: str | None) -> UserSettings:
        """Return a copy whose Godot choice is replaced."""
        return UserSettings(recent_projects=self.recent_projects, godot_path=godot_path)


# {
#   "責務": "利用者設定ファイルの保存先を決める",
#   "処理": [
#     "1: 環境変数 OBAKE_ENGINE_SETTINGS があれば、そのパスを使う",
#     "2: Windows は %LOCALAPPDATA%（無ければ ~/AppData/Local）の obake-engine の下に置く",
#     "3: それ以外は XDG_CONFIG_HOME（無ければ ~/.config）の obake-engine の下に置く"
#   ],
#   "引数": [],
#   "戻り値": "settings.json の絶対パス"
# }
def default_settings_path() -> Path:
    """Choose the per-user settings file; the environment variable overrides it."""
    override = os.environ.get(SETTINGS_ENV)
    if override:
        return Path(override).resolve()
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA")
        root = Path(base) if base else _home_directory() / "AppData" / "Local"
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        root = Path(xdg) if xdg else _home_directory() / ".config"
    return (root / "obake-engine" / "settings.json").resolve()


# {
#   "責務": "利用者のホームフォルダーを返す。決められない環境は OSError にして、呼び出し側が理由を表示できるようにする",
#   "処理": "Path.home() を使い、RuntimeError は OSError に読み替える",
#   "引数": [],
#   "戻り値": "ホームフォルダーのパス",
#   "エラー": "OSError: ホームフォルダーを決められない場合"
# }
def _home_directory() -> Path:
    """Return the home folder, or raise OSError when this environment has none."""
    try:
        return Path.home()
    except RuntimeError as exc:
        raise OSError("利用者のホームフォルダーを決められません") from exc


# {
#   "責務": "JSON の解析失敗を、利用者に分かる位置付きの日本語にする",
#   "処理": "行と列（1始まり）を使って文を作る",
#   "引数": {"exc": "json が投げた JSONDecodeError"},
#   "戻り値": "日本語の説明の文字列"
# }
def describe_json_error(exc: json.JSONDecodeError) -> str:
    """Explain a JSON syntax error with its line and column."""
    return f"JSONの書式が正しくありません（{exc.lineno}行目の{exc.colno}文字目）"


# {
#   "責務": "ファイルの内容から利用者設定を作る。形が違えば理由付きで拒否する",
#   "処理": "JSON を解析し、schema_version・recent_projects・godot_path の型を確かめる。最大件数を超える分は捨てる",
#   "引数": {"text": "設定ファイルの中身"},
#   "戻り値": "読めた UserSettings",
#   "エラー": "ValueError: 形式が不正な場合（理由の文）"
# }
def _parse(text: str) -> UserSettings:
    """Validate the whole file before trusting any of its values."""
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError(describe_json_error(exc)) from exc
    if not isinstance(raw, dict):
        raise ValueError("設定ファイルは JSON のオブジェクトにしてください")
    if raw.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("設定ファイルの schema_version が未対応です")
    recent = raw.get("recent_projects")
    if not isinstance(recent, list) or not all(
        isinstance(item, str) and item.strip() for item in recent
    ):
        raise ValueError("recent_projects は空でない文字列の一覧にしてください")
    godot = raw.get("godot_path")
    if godot is not None and (not isinstance(godot, str) or not godot.strip()):
        raise ValueError("godot_path は文字列か null にしてください")
    unique: list[str] = []
    seen: set[str] = set()
    for item in recent:
        key = _key(item)
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return UserSettings(tuple(unique[:MAX_RECENT_PROJECTS]), godot)


# {
#   "責務": "パスを同じ項目と比べる形にする",
#   "処理": "正規化し、Windows だけ大文字小文字を区別しない形にする",
#   "引数": {"text": "パスの文字列"},
#   "戻り値": "比較用の文字列"
# }
def _key(text: str) -> str:
    """Normalize a path for comparison; Windows paths are case-insensitive."""
    return os.path.normcase(os.path.normpath(os.path.abspath(text)))


# {
#   "責務": "利用者設定ファイルを読み、原子的に保存する",
#   "フィールド": ["_path: 保存先を指定した場合のパス（None なら利用時に既定の場所を使う）"]
# }
class SettingsStore:
    """Read and write the per-user settings without ever losing a broken file silently."""

    # {
    #   "責務": "保存先を決めて持つ",
    #   "処理": "引数を保持する。保存先の実体は利用時に決めるため、環境変数の変更に追従する",
    #   "引数": {"path": "保存先（省略時は既定の場所）"},
    #   "戻り値": []
    # }
    def __init__(self, path: Path | None = None) -> None:
        self._path = path

    # {
    #   "責務": "今の保存先を返す",
    #   "処理": "指定があればそれを、無ければ既定の場所を返す",
    #   "引数": [],
    #   "戻り値": "settings.json の絶対パス"
    # }
    @property
    def path(self) -> Path:
        """Return the file that load and save use right now."""
        return self._path if self._path is not None else default_settings_path()

    # {
    #   "責務": "設定を読む。無い・壊れている時は既定値で動けるようにする",
    #   "処理": [
    #     "1: ファイルが無ければ既定値を返す（問題なし）",
    #     "2: 読めない・形が違う時は既定値と理由を返す。ファイルは消さない"
    #   ],
    #   "引数": [],
    #   "戻り値": "(設定, 問題の文。問題が無ければ None)"
    # }
    def load(self) -> tuple[UserSettings, str | None]:
        """Return defaults plus the reason when the file cannot be trusted."""
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return UserSettings(), None
        except UnicodeDecodeError:
            # 文字として読めないファイルは壊れた設定と同じ扱いにする（保存時に退避される）
            return UserSettings(), "設定ファイルが UTF-8 の文字列として読めません"
        except OSError as exc:
            return UserSettings(), f"設定ファイルを読めませんでした: {exc}"
        try:
            return _parse(text), None
        except ValueError as exc:
            return UserSettings(), str(exc)

    # {
    #   "責務": "設定を保存する。壊れたファイルは上書きせず退避してから保存する。ほかのエンジンの同時の保存を待つ",
    #   "処理": [
    #     "1: 保存先のフォルダーを作る",
    #     "2: 排他ロックを取る（ほかのエンジンの保存が終わるまで待つ）",
    #     "3: 既存ファイルの扱い・書込みは _save_locked と同じ（壊れたファイルの退避、原子的な保存）"
    #   ],
    #   "引数": {"settings": "保存する設定"},
    #   "戻り値": "壊れたファイルを退避した先のパス（退避しなかった時は None）",
    #   "副作用": "設定ファイルを書き換える。壊れたファイルを退避する。ロックファイルを作る",
    #   "エラー": "OSError: 保存・退避・読込・ロックの失敗（呼び出し側が理由を表示する）"
    # }
    def save(self, settings: UserSettings) -> Path | None:
        """Persist settings; report where a broken file was kept aside, if any."""
        path = self.path
        path.parent.mkdir(parents=True, exist_ok=True)
        with exclusive_lock(path):
            return _save_locked(path, settings)

    # {
    #   "責務": "最新の設定を読み、変更を当てて保存する。ほかのエンジンの変更を消さない",
    #   "処理": [
    #     "1: 保存先のフォルダーを作り、排他ロックを取る",
    #     "2: 最新のファイルを読む。無い・壊れている・UTF-8 として読めない時は current を元にする（壊れたファイルは保存時に退避される）",
    #     "3: 読めない（権限など）時は何も書かず OSError にする",
    #     "4: 読んだ設定に change を当て、_save_locked で保存する"
    #   ],
    #   "引数": {
    #     "change": "最新の設定を受けて、変更した設定を返す関数（元の値は変えない想定）",
    #     "current": "ファイルが使えない時の元になる設定（呼び出し側のメモリの値）"
    #   },
    #   "戻り値": "(保存した設定, 退避した先のパス。退避しなかった時は None)",
    #   "副作用": "設定ファイルを書き換える。壊れたファイルを退避する。ロックファイルを作る",
    #   "エラー": "OSError: ロックが取れない・読めない・保存できない時（呼び出し側が理由を表示する）"
    # }
    def update(
        self,
        change: Callable[[UserSettings], UserSettings],
        current: UserSettings,
    ) -> tuple[UserSettings, Path | None]:
        """Apply change to the latest saved settings and save the result under the lock."""
        path = self.path
        path.parent.mkdir(parents=True, exist_ok=True)
        with exclusive_lock(path):
            base = _latest_or(path, current)
            settings = change(base)
            moved = _save_locked(path, settings)
        return settings, moved

    # {
    #   "責務": "今の保存先から最新の設定を読む。読めない時は None にして、呼び出し側のメモリを保てるようにする",
    #   "処理": "ロックを取らずに読む（保存は原子的な差し替えなので途中の内容は見えない）。無い・読めない・形が不正なら None",
    #   "引数": [],
    #   "戻り値": "読めた設定（無い・壊れている・読めない時は None）",
    #   "副作用": "なし（読むだけ。通知も出さない）"
    # }
    def latest(self) -> UserSettings | None:
        """Return the saved settings, or None when the file is missing, broken or unreadable."""
        try:
            text = self.path.read_text(encoding="utf-8")
        except (OSError, ValueError):
            return None
        try:
            return _parse(text)
        except ValueError:
            return None


# {
#   "責務": "ロックを取った後で、設定ファイルへ設定を書く。壊れたファイルは退避してから上書きする",
#   "処理": [
#     "1: 既存ファイルが読めて形が不正なら、.broken（重なる時は .broken2 ...）へ移す",
#     "2: 既存ファイルが読めない（権限など）時は何もせず例外にする（壊れていない可能性があるため）",
#     "3: 原子的な書き込みで保存する"
#   ],
#   "引数": {
#     "path": "保存先の設定ファイル（呼び出し側が排他ロックを取っていること）",
#     "settings": "保存する設定"
#   },
#   "戻り値": "壊れたファイルを退避した先のパス（退避しなかった時は None）",
#   "副作用": "設定ファイルを書き換える。壊れたファイルを退避する",
#   "エラー": "OSError: 読込・退避・保存の失敗"
# }
def _save_locked(path: Path, settings: UserSettings) -> Path | None:
    """Write settings while the caller holds the lock; keep a broken file aside first."""
    moved: Path | None = None
    if path.exists():
        try:
            _parse(path.read_text(encoding="utf-8"))
        except UnicodeDecodeError:
            # UTF-8 として読めないファイルも壊れた設定として退避する
            moved = _move_aside(path)
        except ValueError:
            moved = _move_aside(path)
    payload = {
        "schema_version": SCHEMA_VERSION,
        "recent_projects": list(settings.recent_projects),
        "godot_path": settings.godot_path,
    }
    write_text_atomic(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
    return moved


# {
#   "責務": "ロックの中で最新の設定を読む。無い・壊れている時は元の設定を使う",
#   "処理": "読んで解析する。無い（FileNotFoundError）、UTF-8 として読めない、形が不正な時は current を返す。ほかの OSError は送出する",
#   "引数": {
#     "path": "設定ファイル",
#     "current": "ファイルが使えない時の元になる設定"
#   },
#   "戻り値": "読めた最新の設定、または current",
#   "エラー": "OSError: 権限などで読めない時（上書きしないため送出する）"
# }
def _latest_or(path: Path, current: UserSettings) -> UserSettings:
    """Read the newest saved settings, or fall back to current when the file cannot be trusted."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return current
    except UnicodeDecodeError:
        # 壊れた設定と同じ扱い（保存時に退避される）
        return current
    try:
        return _parse(text)
    except ValueError:
        return current


# {
#   "責務": "壊れた設定ファイルを空いている .broken 名へ移す",
#   "処理": ".broken、.broken2 の順に、存在しない名前へ os.replace で移す",
#   "引数": {"path": "壊れた設定ファイル"},
#   "戻り値": "移した先のパス"
# }
def _move_aside(path: Path) -> Path:
    """Keep the broken file under a name that no earlier backup uses."""
    target = path.with_name(f"{path.name}.broken")
    index = 2
    while target.exists():
        target = path.with_name(f"{path.name}.broken{index}")
        index += 1
    os.replace(path, target)
    return target
