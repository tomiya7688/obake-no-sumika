"""requirements.txt の版条件を、いまのPython環境が満たしているか確かめる。

importできるだけでは、古い版が残っていても気づけない。ネットワークは使わない。
終了コード 0: すべて満たす / 1: 不足・版違いがある（不足の一覧を標準出力へ） / 2: 読めない。
"""

from __future__ import annotations

import importlib
import sys
from importlib import metadata
from pathlib import Path
from typing import Any


def _load_packaging() -> Any:
    """packaging の requirements モジュールを返す。venvに無ければ pip 同梱版を使う。"""
    try:
        return importlib.import_module("packaging.requirements")
    except ImportError:
        return importlib.import_module("pip._vendor.packaging.requirements")


_requirements = _load_packaging()
Requirement = _requirements.Requirement
InvalidRequirement = _requirements.InvalidRequirement


# {
#   責務: [
#     unsatisfied: requirements の各行のうち、未導入または版条件を外れているものを返す
#   ]
#   処理: [
#     1: 空行・コメント・オプション行（-r など）を除く
#     2: 各行をパースし、導入済みの版が条件に合うかを確かめる
#   ]
#   引数: [
#     text: requirements.txt の本文
#     versions: 導入済みの {パッケージ名: 版}。省略時は現在の環境から取る
#   ]
#   戻り値: [
#     problems: 「pygame（要求 >=2.5.2,<3 / 導入 1.9.6）」のような説明の一覧
#   ]
#   エラー: [
#     ValueError: 解釈できない行があるとき
#   ]
# }
def unsatisfied(text: str, versions: dict[str, str] | None = None) -> list[str]:
    problems: list[str] = []
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        try:
            requirement = Requirement(line)
        except InvalidRequirement as error:
            raise ValueError(f"requirements の行を解釈できません: {line}") from error
        if requirement.marker is not None and not requirement.marker.evaluate():
            continue
        if versions is None:
            try:
                installed: str | None = metadata.version(requirement.name)
            except metadata.PackageNotFoundError:
                installed = None
        else:
            installed = versions.get(requirement.name)
        if installed is None:
            problems.append(f"{requirement.name}（未導入 / 要求 {requirement.specifier}）")
        elif not requirement.specifier.contains(installed, prereleases=True):
            problems.append(
                f"{requirement.name}（要求 {requirement.specifier} / 導入 {installed}）"
            )
    return problems


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    path = Path(args[0]) if args else Path("requirements.txt")
    try:
        problems = unsatisfied(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(error)
        return 2
    for problem in problems:
        print(problem)
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
