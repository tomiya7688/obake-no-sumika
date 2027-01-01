from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
# 利用者設定の環境変数（engine/user_settings.py の SETTINGS_ENV と同じ名前）
SETTINGS_ENV = "OBAKE_ENGINE_SETTINGS"
# 評価の子プロセスに渡す、存在しない設定ファイル（既定値だけで動かすため）
NO_USER_SETTINGS = PROJECT_ROOT / "tmp" / "evaluation" / "no-user-settings.json"
RUNTIME_LOG = Path("tmp/evaluation/runtime.jsonl")
GODOT_LOG = Path("tmp/evaluation/godot.jsonl")

STATUS_PASS = "pass"
STATUS_FAIL = "fail"
STATUS_SKIP = "skip"
STATUS_ENVIRONMENT_ERROR = "environment error"
UNIT_TEST_LABEL = "unit tests"
# 確認名 -> その確認が動くために必要な環境名（tkinter / godot）。ここに無い確認は環境に依存しない
ENVIRONMENT_REQUIREMENTS = {
    "required Godot smoke": "godot",
    "Godot evaluation log": "godot",
    "evaluation log comparison": "godot",
}


# {
#   "責務": "確認そのものを始められなかったことを、コードの失敗と区別して伝える例外",
#   "フィールド": []
# }
class CheckEnvironmentError(RuntimeError):
    pass


# {
#   "責務": "プロジェクトの Python で tkinter を import できるかを確かめる",
#   "処理": "子プロセスで import tkinter を実行し、終了コードが0なら利用可能とする。GUI は開かない",
#   "引数": {"python": "確かめる Python 実行ファイル"},
#   "戻り値": "利用できれば True。import に失敗したか起動できなければ False"
# }
def probe_tkinter(python: Path) -> bool:
    try:
        completed = subprocess.run(
            [str(python), "-c", "import tkinter"],
            capture_output=True,
            check=False,
            cwd=PROJECT_ROOT,
        )
    except OSError:
        return False
    return completed.returncode == 0


# {
#   "責務": "Godot 4 の実行ファイルが解決できるかを確かめる",
#   "処理": "engine.godot_runner.resolve_godot を呼び、見つからない・不正な指定なら False にする。版の検証や起動はしない",
#   "引数": [],
#   "戻り値": "解決できれば True。見つからない場合と GODOT_BIN が不正な場合は False"
# }
def probe_godot() -> bool:
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))
    from engine.godot_runner import resolve_godot

    try:
        resolve_godot(use_user_settings=False)
    except (FileNotFoundError, ValueError):
        return False
    return True


# {
#   "責務": "確認に必要な環境（tkinter・Godot）が揃っているかを、確認の前に1回だけ調べる",
#   "処理": "tkinter は project_python で probe_tkinter を呼び、Godot は probe_godot を呼ぶ",
#   "引数": {"project_root": "確認対象のプロジェクトのルート"},
#   "戻り値": "環境名から利用可否へ写す辞書（キー: tkinter, godot）"
# }
def probe_environment(project_root: Path) -> dict[str, bool]:
    return {
        "tkinter": probe_tkinter(project_python(project_root)),
        "godot": probe_godot(),
    }


# {
#   "責務": "1つの確認の結果を pass / fail / skip / environment error のどれかに分類する",
#   "処理": "成功は pass。ただし単体テストで環境不足の skip が出た場合は skip（strict なら environment error）。失敗は、その確認が必要とする環境が無い場合だけ environment error、それ以外は fail",
#   "引数": {
#     "label": "確認名",
#     "ok": "確認の子プロセスが成功（終了コード0）したか",
#     "missing": "不足している環境名の集合",
#     "strict": "CI 用の --require-godot 指定時は True。単体テストの環境不足 skip を失敗扱いにする"
#   },
#   "戻り値": "状態名の文字列（pass, fail, skip, environment error のどれか）"
# }
def classify_result(label: str, ok: bool, missing: set[str], strict: bool = False) -> str:
    if ok:
        if label == UNIT_TEST_LABEL and missing:
            # 環境不足の単体テストは黙って通さない。CI では skip を環境エラーにする
            return STATUS_ENVIRONMENT_ERROR if strict else STATUS_SKIP
        return STATUS_PASS
    needed = ENVIRONMENT_REQUIREMENTS.get(label)
    if needed is not None and needed in missing:
        return STATUS_ENVIRONMENT_ERROR
    return STATUS_FAIL


def project_python(project_root: Path) -> Path:
    candidate = project_root / ".venv" / "Scripts" / "python.exe"
    if candidate.is_file():
        return candidate
    return Path(sys.executable)


def iter_python_files(project_root: Path) -> list[Path]:
    ignored_parts = {".git", ".venv", ".godot", "tmp", "__pycache__"}
    files = []
    for path in project_root.rglob("*.py"):
        if ignored_parts.intersection(path.relative_to(project_root).parts):
            continue
        files.append(path)
    return sorted(files)


def build_checks(
    project_root: Path,
    frame_count: int,
    require_godot: bool = False,
) -> list[tuple[str, list[str], dict[str, str]]]:
    python = str(project_python(project_root))
    dummy_env = {"SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"}
    py_files = [str(path.relative_to(project_root)) for path in iter_python_files(project_root)]
    checks = [
        ("py_compile", [python, "-m", "py_compile", *py_files], {}),
        ("unit tests", [python, "-m", "unittest", "discover", "-s", "tests", "-v"], {}),
        ("engine manifest", [python, "engine_app.py", "--validate"], {}),
        (
            "standard game smoke",
            [python, "game.py", "--test-frames", str(frame_count), "--seed", "12345"],
            dummy_env,
        ),
        (
            "runtime evaluation log",
            [
                python,
                "game.py",
                "--test-frames",
                "60",
                "--seed",
                "12345",
                "--evaluation-log",
                str(RUNTIME_LOG),
                "--evaluation-interval",
                "10",
            ],
            dummy_env,
        ),
        (
            "special project validate",
            [python, "projects/obakeno_sumika_special/game.py", "--validate"],
            {},
        ),
    ]
    if require_godot:
        # The normal unit suite may skip an unconfigured Godot. This separate
        # CLI check must actually launch Godot 4 and return a successful exit.
        checks.insert(
            0,
            (
                "required Godot smoke",
                [
                    python,
                    "engine_app.py",
                    "--playtest-godot",
                    "--headless",
                    "--test-frames",
                    str(frame_count),
                    "--seed",
                    "12345",
                ],
                {},
            ),
        )
        # Godotの評価ログを実際に作り、Python版のログと形・範囲を比べる（値は比べない）。
        # Python側のログは上の "runtime evaluation log" が先に作る
        checks.append(
            (
                "Godot evaluation log",
                [
                    python,
                    "engine_app.py",
                    "--playtest-godot",
                    "--headless",
                    "--test-frames",
                    "60",
                    "--seed",
                    "12345",
                    "--evaluation-log",
                    str(GODOT_LOG),
                ],
                {},
            )
        )
        checks.append(
            (
                "evaluation log comparison",
                [
                    python,
                    "tools/evaluation_compare/script/compare.py",
                    "--python-log",
                    str(RUNTIME_LOG),
                    "--godot-log",
                    str(GODOT_LOG),
                ],
                {},
            )
        )
        checks.append(
            (
                "context responsibilities",
                [
                    python,
                    "tools/context/script/audit.py",
                    "--strict",
                    "--scope",
                    "engine",
                    "--scope",
                    "tools",
                    "--scope",
                    "godot",
                    "--scope",
                    "scripts",
                    "--scope",
                    ".github",
                ],
                {},
            )
        )
    return checks


def snapshot_shared_json(project_root: Path) -> dict[str, bytes]:
    """Capture source inputs, never generated evaluation logs or temp fixtures."""
    roots = (project_root, project_root / "projects" / "obakeno_sumika_special")
    return {
        path.relative_to(project_root).as_posix(): path.read_bytes()
        for root in roots
        for path in sorted(root.glob("*.json"))
    }


# {
#   "責務": "1つの確認コマンドを子プロセスで実行し、成否を返す",
#   "処理": "環境変数を複製して上書きし、子プロセスを起動する。起動できない場合は環境エラーにする",
#   "引数": {
#     "label": "表示する確認名",
#     "command": "実行するコマンドと引数のリスト",
#     "extra_env": "子プロセスに追加で渡す環境変数"
#   },
#   "戻り値": "終了コードが0なら True、0以外なら False",
#   "エラー": "子プロセスを起動できない場合は CheckEnvironmentError を送出する"
# }
def run_check(label: str, command: list[str], extra_env: dict[str, str]) -> bool:
    env = os.environ.copy()
    env.update(extra_env)
    # 評価は利用者設定（最近のプロジェクト・Godotの場所）に左右されないよう、存在しない設定ファイルを指す
    env[SETTINGS_ENV] = str(NO_USER_SETTINGS)
    print(f"[RUN] {label}", flush=True)
    try:
        result = subprocess.run(command, cwd=PROJECT_ROOT, env=env)
    except OSError as exc:
        # Python や実行ファイルが無いなど、確認そのものが始まらない状態
        print(f"[ENV] {label}: 実行できません: {exc}", flush=True)
        raise CheckEnvironmentError(label) from exc
    if result.returncode == 0:
        print(f"[OK] {label}")
        return True
    print(f"[FAIL] {label}: exit={result.returncode}")
    return False


def validate_runtime_log(project_root: Path, log_path: Path) -> bool:
    path = project_root / log_path
    if not path.is_file():
        print(f"[FAIL] runtime evaluation log format: missing {log_path}")
        return False
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines:
        print("[FAIL] runtime evaluation log format: empty log")
        return False
    try:
        payload = json.loads(lines[0])
    except ValueError:
        print("[FAIL] runtime evaluation log format: invalid json")
        return False
    ghosts = payload.get("ghosts")
    objects = payload.get("objects")
    if not isinstance(ghosts, list) or len(ghosts) < 2:
        print("[FAIL] runtime evaluation log format: missing ghosts")
        return False
    if not isinstance(objects, list):
        print("[FAIL] runtime evaluation log format: missing objects")
        return False
    required_ghost_keys = {"name", "x", "y", "vx", "vy", "facing", "action"}
    if not required_ghost_keys.issubset(ghosts[0]):
        print("[FAIL] runtime evaluation log format: incomplete ghost payload")
        return False
    print("[OK] runtime evaluation log format")
    return True


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run project evaluation checks.")
    parser.add_argument("--frames", type=int, default=900)
    parser.add_argument(
        "--require-godot",
        action="store_true",
        help="Require a real Godot 4 smoke and strict context audit (CI mode).",
    )
    args = parser.parse_args(argv)
    if args.frames <= 0:
        parser.error("--frames must be positive")
    return args


# {
#   "責務": "全確認を実行し、結果を pass / fail / skip / environment error の区分で表示して終了コードを決める",
#   "処理": "共有JSONを記録し、環境を調べ、各確認を実行して状態を集計する。環境エラーと失敗は非0、skip だけなら0を返す",
#   "引数": {"argv": "コマンドライン引数（省略時は sys.argv）"},
#   "戻り値": "0: 失敗と環境エラーが無い。1: 失敗または環境エラーがある"
# }
def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    failures = []
    statuses: list[tuple[str, str]] = []
    try:
        before = snapshot_shared_json(PROJECT_ROOT)
    except OSError as exc:
        print(f"[FAIL] shared JSON snapshot: {exc}")
        return 1
    environment = probe_environment(PROJECT_ROOT)
    missing = {name for name, available in environment.items() if not available}
    print("[ENV] tkinter=" + ("利用可" if environment["tkinter"] else "無し"))
    print("[ENV] Godot 4=" + ("利用可" if environment["godot"] else "無し"))
    if not args.require_godot:
        print("[SKIP] Godot 系の確認: --require-godot 未指定のため実行しない")
        statuses.append(("Godot 系の確認", STATUS_SKIP))
    for label, command, extra_env in build_checks(PROJECT_ROOT, args.frames, args.require_godot):
        try:
            ok = run_check(label, command, extra_env)
        except CheckEnvironmentError:
            failures.append(label)
            statuses.append((label, STATUS_ENVIRONMENT_ERROR))
            continue
        status = classify_result(label, ok, missing, strict=args.require_godot)
        if status in (STATUS_FAIL, STATUS_ENVIRONMENT_ERROR):
            failures.append(label)
        elif label == "runtime evaluation log" and not validate_runtime_log(
            PROJECT_ROOT, RUNTIME_LOG
        ):
            failures.append("runtime evaluation log format")
            status = STATUS_FAIL
        if status == STATUS_SKIP:
            print(f"[SKIP] {label}: 環境不足の一部を skip（不足: {', '.join(sorted(missing))}）")
        statuses.append((label, status))
    try:
        after = snapshot_shared_json(PROJECT_ROOT)
        changed = sorted(
            name for name in before.keys() | after.keys() if before.get(name) != after.get(name)
        )
        if changed:
            print("[FAIL] shared JSON unchanged: " + ", ".join(changed))
            failures.append("shared JSON unchanged")
            statuses.append(("shared JSON unchanged", STATUS_FAIL))
        else:
            print("[OK] shared JSON unchanged")
            statuses.append(("shared JSON unchanged", STATUS_PASS))
    except OSError as exc:
        print(f"[FAIL] shared JSON snapshot: {exc}")
        failures.append("shared JSON snapshot")
        statuses.append(("shared JSON snapshot", STATUS_FAIL))
    print("結果:")
    for label, status in statuses:
        print(f"  {status:<17} {label}")
    if failures:
        print("FAILED: " + ", ".join(failures))
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
