"""Shared source-playtest preparation; Python gameplay and Tk are not imported."""

from __future__ import annotations

import copy
import gc
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
from threading import Thread
from typing import Any

from .manifest_loader import load_project_manifest
from .project_manifest import ProjectManifest
from .user_settings import SettingsStore

RUNTIME_ROOT = Path(__file__).resolve().parents[1] / "godot"
GODOT_REQUIRED_CHARACTER_IDS = frozenset({"kadoka", "maru"})
# Godot's String.strip_edges() strips code points through U+0020.
GODOT_ID_EDGE_CHARACTERS = "".join(map(chr, range(33)))


# {
#   "責務": "現行のGodotランタイムで実行できるプロジェクト構成かどうかを判定する",
#   "処理": [
#     "1: project_type が standard か確認する",
#     "2: characters のUTF-8 JSONを読み、IDの前後をGodotと同じ方法で整えて kadoka と maru の2体ちょうどか確認する"
#   ],
#   "引数": {"manifest": "判定対象のプロジェクト定義"},
#   "戻り値": {"supported": "Godot版で起動できる構成なら True"}
# }
def supports_godot_runtime(manifest: ProjectManifest) -> bool:
    """Return True when the current Godot runtime supports the project data."""
    if manifest.project_type != "standard":
        return False
    characters_path = manifest.content.get("characters")
    if characters_path is None or not characters_path.is_file():
        return False
    try:
        data = json.loads(characters_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return False
    characters = data.get("characters") if isinstance(data, dict) else None
    if not isinstance(characters, list) or len(characters) != len(GODOT_REQUIRED_CHARACTER_IDS):
        return False
    ids = {
        character_id.strip(GODOT_ID_EDGE_CHARACTERS)
        for entry in characters
        if isinstance(entry, dict) and isinstance(character_id := entry.get("id"), str)
    }
    return ids == GODOT_REQUIRED_CHARACTER_IDS


# {
#   責務: [
#     GodotInvocation: 検証済みで変更できない起動引数と、起動時に選んでいたプロジェクトの定義を持つ
#   ]
#   フィールド: [
#     command: Godotへ渡す実行ファイルと引数の並び
#     manifest: 起動時に選んでいたプロジェクトの定義
#   ]
# }
@dataclass(frozen=True)
class GodotInvocation:
    """Validated immutable arguments and the selected project's current definition."""

    command: tuple[str, ...]
    manifest: ProjectManifest


# {
#   責務: [
#     choose_godot: 使うGodot実行ファイルと、それを選んだ根拠（引数・環境変数・利用者設定・自動検出）を決める
#   ]
#   処理: [
#     1: 引数があればそれを、無ければ環境変数 GODOT_BIN を使う
#     2: 指定があるのに空や存在しないなら例外にし、別の候補へ落とさない
#     3: 指定が無く use_user_settings が真なら、利用者設定の godot_path を使う。そのファイルが無ければ例外にする
#     4: どれも無ければ PATH から godot、godot4 の順に探す
#   ]
#   引数: [
#     executable: 指定するGodot実行ファイル（省略可）
#     use_user_settings: 利用者設定を見るか（テストや評価の検査では False にして設定に左右されないようにする）
#   ]
#   戻り値: [
#     source: 選んだ根拠の文字列（"引数"・"環境変数 GODOT_BIN"・"利用者設定"・"自動検出"）
#     path: 解決済みのGodot実行ファイルのパス
#   ]
#   エラー: [
#     ValueError: GODOT_BIN が空の場合
#     FileNotFoundError: 指定・設定・検出したファイルが無い場合
#   ]
# }
# {
#   "責務": "Godot 実行ファイルが見つからない理由を、文字列を照合せずに種類で区別できるようにする",
#   "フィールド": [
#     "kind: 見つからなかった指定の種類（auto: 自動検出, env: GODOT_BIN, arg: 引数, settings: 利用者設定）",
#     "path: 確かめたパス（自動検出の時は None）"
#   ]
# }
class GodotNotFoundError(FileNotFoundError):
    """A FileNotFoundError that also says which kind of choice was missing."""

    # {
    #   "責務": "見つからなかった理由の例外を作る",
    #   "処理": "メッセージを FileNotFoundError に渡し、種類とパスを属性に保持する",
    #   "引数": {
    #     "message": "従来どおりの英語の文（CLI の表示に使う）",
    #     "kind": "auto・env・arg・settings のいずれか",
    #     "path": "確かめたパス（省略可）"
    #   },
    #   "戻り値": []
    # }
    def __init__(self, message: str, *, kind: str, path: Path | None = None) -> None:
        super().__init__(message)
        self.kind = kind
        self.path = path


# {
#   "責務": "見つからなかった Godot を、作業画面・エディターに出す日本語の文にする（英語の例外文を画面に出さない）",
#   "処理": [
#     "1: kind で分ける。auto は「Godot の場所」の「変更」での指定を、env は GODOT_BIN が指すファイルが無いことを、settings は利用者設定のパスと「自動検出に戻す」を示す",
#     "2: それ以外の種類は例外の文（str(exc)）をそのまま返す"
#   ],
#   "引数": {"exc": "choose_godot などが投げた GodotNotFoundError"},
#   "戻り値": "画面に出す日本語の文"
# }
def describe_missing_godot(exc: GodotNotFoundError) -> str:
    """Explain a missing Godot by its kind, never by matching the message text."""
    if exc.kind == "auto":
        return "Godot 4 が見つかりません。エンジンのホームにある「Godot の場所」の「変更」で、実行ファイルを選んでください"
    if exc.kind == "env":
        return f"環境変数 GODOT_BIN が指すファイルがありません: {exc.path}"
    if exc.kind == "settings":
        return f"利用者設定の Godot が見つかりません: {exc.path}。エンジンのホームにある「自動検出に戻す」で直せます"
    return str(exc)


def choose_godot(
    executable: Path | None = None, *, use_user_settings: bool = True
) -> tuple[str, Path]:
    """An explicit path, then GODOT_BIN, then the saved choice; an invalid one never falls back."""
    configured = str(executable) if executable is not None else os.environ.get("GODOT_BIN")
    if configured is not None:
        source = "引数" if executable is not None else "環境変数 GODOT_BIN"
        if not configured.strip():
            raise ValueError("GODOT_BIN must be a non-empty executable path")
        kind = "arg" if executable is not None else "env"
        return source, _existing_file(Path(configured), kind)
    if use_user_settings:
        saved = SettingsStore().load()[0].godot_path
        if saved is not None:
            try:
                return "利用者設定", _existing_file(Path(saved), "settings")
            except GodotNotFoundError as exc:
                # 保存された場所が消えた時は PATH などへ黙って落とさず、直し方を示して止める
                raise GodotNotFoundError(
                    f"利用者設定の Godot が見つかりません: {saved}（「自動検出に戻す」で直せます）",
                    kind="settings",
                    path=exc.path,
                ) from exc
    for name in ("godot", "godot4"):
        found = shutil.which(name)
        if found:
            return "自動検出", Path(found).resolve()
    raise GodotNotFoundError("Godot 4 not found; set GODOT_BIN or pass --godot-bin", kind="auto")


# {
#   責務: [
#     resolve_godot: 使うGodot実行ファイルのパスを決める（choose_godot の結果のパスだけを返す）
#   ]
#   処理: [
#     1: choose_godot に渡して、根拠は捨てる
#   ]
#   引数: [
#     executable: 指定するGodot実行ファイル（省略可）
#     use_user_settings: 利用者設定を見るか（既定は見る）
#   ]
#   戻り値: [
#     path: 解決済みのGodot実行ファイルのパス
#   ]
#   エラー: [
#     ValueError: GODOT_BIN が空の場合
#     FileNotFoundError: 指定・設定・検出したファイルが無い場合
#   ]
# }
def resolve_godot(executable: Path | None = None, *, use_user_settings: bool = True) -> Path:
    """Return only the path; callers that need the reason use choose_godot."""
    return choose_godot(executable, use_user_settings=use_user_settings)[1]


# {
#   責務: [
#     _existing_file: 指定のファイルが存在し、絶対パスへ直して返す
#   ]
#   処理: [
#     1: 絶対パスにして、ファイルなら返す
#     2: ファイルが無ければ、どの指定が無いかを示して例外にする
#   ]
#   引数: [
#     candidate: 指定されたパス
#     kind: 指定の種類（GodotNotFoundError に渡す）
#   ]
#   戻り値: [
#     path: 存在するファイルの絶対パス
#   ]
#   エラー: [
#     GodotNotFoundError: ファイルが無い場合（FileNotFoundError の一種）
#   ]
# }
def _existing_file(candidate: Path, kind: str) -> Path:
    """Reject a missing file instead of falling back to another Godot."""
    resolved = candidate.resolve()
    if not resolved.is_file():
        raise GodotNotFoundError(
            f"Godot executable does not exist: {resolved}", kind=kind, path=resolved
        )
    return resolved


# {
#   "責務": "Godot 4の実行ファイルを起動前に検査し、非対応や失敗なら例外にする",
#   "処理": "--version を10秒以内に実行し、終了コードと版番号の形式を確かめる。Windowsだけコンソール窓を出さない",
#   "引数": {"executable": "検査するGodot実行ファイルのパス"},
#   "戻り値": [],
#   "エラー": "起動失敗・タイムアウト・終了コード非0・版番号不一致でRuntimeError"
# }
def verify_godot(executable: Path) -> None:
    """Reject unsupported versions or failed probes before starting the game."""
    # Windowsだけ CREATE_NO_WINDOW を付ける。他のOSには存在しないため if 分岐の中で参照する。
    creationflags = 0
    if sys.platform == "win32":
        creationflags = subprocess.CREATE_NO_WINDOW
    try:
        probe = subprocess.run(
            [str(executable), "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False,
            creationflags=creationflags,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Godot version check timed out after 10 seconds") from exc
    version = probe.stdout.strip()
    if probe.returncode != 0 or not re.match(r"^4\.\d+\.", version):
        detail = (probe.stdout + probe.stderr).strip()[:4000]
        raise RuntimeError(f"Godot 4 version check failed (exit={probe.returncode}): {detail}")


# {
#   責務: [
#     prepare_godot_invocation: Godotプレイテストの起動引数を、プロジェクトの検証を通してから組み立てる（ゲームは起動しない）
#   ]
#   処理: [
#     1: engine_project.json の標準プロジェクトかを確かめ、マニフェストを読む
#     2: フレーム数・種・評価ログの指定を検証する
#     3: Godot を解決して verify_godot で確かめ、起動引数を組み立てる
#   ]
#   引数: [
#     project_path: engine_project.json のパス
#     executable: Godotの実行ファイル（省略可）
#     headless: 画面なしで実行するか
#     test_frames: 終了するフレーム数（省略可）
#     seed: 乱数の種（省略可）
#     expected_manifest: 画面で選択中の定義（違えば ValueError）
#     evaluation_log: 評価ログの出力先（省略可）
#   ]
#   戻り値: [
#     invocation: 起動引数と定義を持つ GodotInvocation
#   ]
#   エラー: [
#     ValueError: 指定や定義が不正な場合
#     FileNotFoundError: ランタイムや Godot が無い場合
#   ]
# }
def prepare_godot_invocation(
    project_path: Path,
    *,
    executable: Path | None = None,
    headless: bool = False,
    test_frames: int | None = None,
    seed: int | None = None,
    expected_manifest: ProjectManifest | None = None,
    evaluation_log: Path | None = None,
) -> GodotInvocation:
    """Validate synchronously (probe <=10s), without starting the gameplay process."""
    project_path = project_path.resolve()
    if project_path.name != "engine_project.json":
        raise ValueError("Godot playtests require an engine_project.json manifest")
    manifest = load_project_manifest(project_path)
    if manifest.project_type != "standard":
        raise ValueError("Godot playtests currently support standard projects only")
    if not supports_godot_runtime(manifest):
        raise ValueError(
            "Godot版は現在、キャラクターIDが kadoka と maru の2体のプロジェクトのみ対応しています"
        )
    if expected_manifest is not None and expected_manifest != manifest:
        raise ValueError("Selected project differs from engine_project.json; reload the project")
    if test_frames is not None and (type(test_frames) is not int or test_frames <= 0):
        raise ValueError("--test-frames must be a positive integer")
    if headless and test_frames is None:
        raise ValueError("--headless requires --test-frames to finish without a window")
    if seed is not None and (type(seed) is not int or not -(2**63) <= seed < 2**63):
        raise ValueError("--seed must be a signed 64-bit integer")
    if evaluation_log is not None:
        # Godotは作業ディレクトリを基準に書くため、絶対パスで渡す。親フォルダーは自動作成しない
        evaluation_log = evaluation_log.absolute()
        if not evaluation_log.parent.is_dir():
            raise ValueError(
                f"--evaluation-log の親フォルダーがありません: {evaluation_log.parent}"
            )
        if evaluation_log.is_dir():
            raise ValueError(f"--evaluation-log はファイルを指定してください: {evaluation_log}")
    if not (RUNTIME_ROOT / "project.godot").is_file():
        raise FileNotFoundError(f"Source Godot runtime is missing: {RUNTIME_ROOT}")
    godot = resolve_godot(executable)
    verify_godot(godot)
    command = [str(godot), "--path", str(RUNTIME_ROOT)]
    if headless:
        command.append("--headless")
    if test_frames is not None:
        command.extend(["--fixed-fps", "60"])
    # Engine flags stay before '--'; selected project data belongs to the game.
    command.extend(["--", "--content-root", str(manifest.root)])
    if test_frames is not None:
        command.extend(["--test-frames", str(test_frames)])
    if seed is not None:
        command.extend(["--seed", str(seed)])
    if evaluation_log is not None:
        command.extend(["--evaluation-log", str(evaluation_log)])
    return GodotInvocation(tuple(command), manifest)


# {
#   "責務": "Godotの起動準備（検証と引数の組み立て）を、呼び出し側を止めないワーカースレッドで始める",
#   "処理": [
#     "1: 相対パスと選択中の定義を呼び出し時点で固定する",
#     "2: 呼び出し側（画面ではUI）スレッドで gc.collect し、Tkオブジェクトをワーカー側で破棄させない",
#     "3: デーモンスレッドで prepare_godot_invocation を実行し、結果か例外を Future に入れる"
#   ],
#   "引数": {
#     "project_path": "engine_project.json のパス",
#     "executable": "Godotの実行ファイル（指定なしは自動検出）",
#     "headless": "画面なしで実行するか",
#     "test_frames": "指定フレームで終了する場合のフレーム数",
#     "seed": "乱数の種",
#     "expected_manifest": "画面で選択中の定義",
#     "evaluation_log": "評価ログの出力先"
#   },
#   "戻り値": {"future": "GodotInvocation または例外を持つ Future"}
# }
def prepare_godot_invocation_async(
    project_path: Path,
    *,
    executable: Path | None = None,
    headless: bool = False,
    test_frames: int | None = None,
    seed: int | None = None,
    expected_manifest: ProjectManifest | None = None,
    evaluation_log: Path | None = None,
) -> Future[GodotInvocation]:
    """Prepare on a daemon worker; never start gameplay or access GUI widgets."""
    # Capture relative paths and mutable selection data before another project
    # or working directory can be selected. Files are read by the worker.
    project_path = project_path.absolute()
    executable = executable.absolute() if executable is not None else None
    # 指定したときだけ渡す（指定なしの呼び出しは従来どおり）
    extra: dict[str, Any] = (
        {"evaluation_log": evaluation_log.absolute()} if evaluation_log is not None else {}
    )
    selection = copy.deepcopy(expected_manifest)
    future: Future[GodotInvocation] = Future()

    def prepare() -> None:
        if not future.set_running_or_notify_cancel():
            return
        try:
            invocation = prepare_godot_invocation(
                project_path,
                executable=executable,
                headless=headless,
                test_frames=test_frames,
                seed=seed,
                expected_manifest=selection,
                **extra,
            )
        except BaseException as exc:
            # Match Future executors: failures belong to the requesting caller,
            # including unexpected worker exits, instead of leaving it pending.
            future.set_exception(exc)
        else:
            future.set_result(invocation)

    try:
        # 循環参照のTkオブジェクトがワーカー側のGCで破棄されると Tcl が異常終了するため、先に回収する
        gc.collect()
        Thread(target=prepare, name="godot-preparation", daemon=True).start()
    except Exception as exc:
        future.set_exception(exc)
    return future


# {
#   責務: [
#     run_godot: Godotを起動し、終了まで待って終了コードを返す
#   ]
#   処理: [
#     1: prepare_godot_invocation で検証と引数の組み立てを行う
#     2: プロジェクトのフォルダーを作業ディレクトリにして起動し、終了を待つ
#     3: 終了コードを返す
#   ]
#   引数: [
#     project_path: engine_project.json のパス
#     executable: Godotの実行ファイル（省略可）
#     headless: 画面なしで実行するか
#     test_frames: 終了するフレーム数（省略可）
#     seed: 乱数の種（省略可）
#     evaluation_log: 評価ログの出力先（省略可）
#   ]
#   戻り値: [
#     returncode: Godotの終了コード
#   ]
# }
def run_godot(
    project_path: Path,
    *,
    executable: Path | None = None,
    headless: bool = False,
    test_frames: int | None = None,
    seed: int | None = None,
    evaluation_log: Path | None = None,
) -> int:
    """Run until the game exits, inheriting output and returning its exit code."""
    extra: dict[str, Any] = {"evaluation_log": evaluation_log} if evaluation_log is not None else {}
    invocation = prepare_godot_invocation(
        project_path,
        executable=executable,
        headless=headless,
        test_frames=test_frames,
        seed=seed,
        **extra,
    )
    return subprocess.run(
        list(invocation.command), cwd=invocation.manifest.root, check=False
    ).returncode
