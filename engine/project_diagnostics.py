"""プロジェクトの構成とデータを、起動前にまとめて診断する（GUIに依存しない）。

実際のゲームの起動と同じ読込（各リポジトリ）を使い、問題を構造化して返す。
例外は外へ出さず、診断として返す。CLI・GUI・自動評価が同じ結果を使う。
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .character_repository import CharacterRepository
from .conversation_repository import ConversationRepository
from .event_repository import EventRepository
from .manifest_loader import load_project_manifest
from .placement_repository import PlacementRepository
from .project_manifest import ProjectManifest
from .room_repository import RoomRepository

ERROR = "error"
WARNING = "warning"
INFO = "info"
SEVERITIES = (ERROR, WARNING, INFO)

# 会話の段階が名前で参照する配置物のタグ（move / take / put）
OBJECT_STEP_TYPES = ("move", "take", "put")


# {
#   責務: [
#     Diagnostic: 診断1件（重大度・コード・説明・対象ファイル）を表す
#   ]
#   フィールド: [
#     severity: error（起動できない・保存できない）/ warning（読み込み時に捨てられる等）/ info
#     code: 機械で扱う短い識別子
#     message: 利用者に見せる説明
#     file: プロジェクトルートからの相対パス（無ければ空）
#   ]
# }
@dataclass(frozen=True)
class Diagnostic:
    """
    {
      責務: [
        Diagnostic: 診断の1件（重大度・コード・説明・対象ファイル）を表す
      ]
      フィールド: [
        severity: error（起動できない・保存できない）/ warning（読み込み時に捨てられる等）/ info
        code: 機械で扱う短い識別子
        message: 利用者に見せる説明
        file: プロジェクトルートからの相対パス（無ければ空）
      ]
    }
    """

    severity: str
    code: str
    message: str
    file: str = ""


def _relative(root: Path, path: Path) -> str:
    try:
        return path.resolve().relative_to(root).as_posix()
    except ValueError:
        return str(path)


# {
#   責務: [
#     diagnose_project: マニフェストから、部屋・キャラクター・イベント・配置物・会話と、その間の参照を診断する
#   ]
#   処理: [
#     1: マニフェストを読む。読めなければ、以降は診断できないので1件だけ返す
#     2: ゲームの起動と同じ順に、部屋・イベント・配置物・キャラクターを読む（読めなければerror）
#     3: 読込時に黙って捨てられる配置・会話をwarningにする
#     4: イベントの必要タグが配置物にあるか、会話が使うタグが配置物にあるかを確認する
#   ]
#   引数: [
#     manifest_path: engine_project.json のパス
#   ]
#   戻り値: [
#     diagnostics: 診断の一覧。問題がなければ空
#   ]
#   副作用: [
#     なし（ファイルを書き換えない）
#   ]
# }
def diagnose_project(manifest_path: Path) -> list[Diagnostic]:
    try:
        manifest = load_project_manifest(manifest_path)
    except (OSError, ValueError) as error:
        return [
            Diagnostic(
                ERROR, "manifest_invalid", f"マニフェストを読めません: {error}", manifest_path.name
            )
        ]
    # 内容のパスが存在しないことは、マニフェストの読込が先に拒否する（manifest_invalid）
    return _diagnose_content(manifest)


def _diagnose_content(manifest: ProjectManifest) -> list[Diagnostic]:
    diagnostics: list[Diagnostic] = []
    root = manifest.root
    content = manifest.content

    def fail(code: str, name: str, error: Exception) -> None:
        diagnostics.append(Diagnostic(ERROR, code, str(error), _relative(root, content[name])))

    room = None
    if "room" in content:
        try:
            room = RoomRepository(content["room"]).load()
        except (OSError, ValueError) as error:
            fail("room_invalid", "room", error)
    events = None
    if "events" in content:
        try:
            events = EventRepository(content["events"]).load()
        except (OSError, ValueError) as error:
            fail("events_invalid", "events", error)
    placements = None
    if room is not None and "placements" in content:
        repository = PlacementRepository(root, content["placements"], (room.width, room.height))
        placements = repository
        for problem in repository.load_problems():
            diagnostics.append(
                Diagnostic(
                    WARNING, "placement_dropped", problem, _relative(root, content["placements"])
                )
            )
    character_ids: tuple[str, ...] = ()
    if room is not None and "characters" in content:
        try:
            characters = CharacterRepository(
                root, content["characters"], (room.width, room.height)
            ).load()
            character_ids = tuple(character.id for character in characters)
        except (OSError, ValueError) as error:
            fail("characters_invalid", "characters", error)
    if events is not None and placements is not None:
        try:
            EventRepository.validate_required_tags(events, placements.tags())
        except ValueError as error:
            diagnostics.append(
                Diagnostic(
                    ERROR, "event_tag_missing", str(error), _relative(root, content["events"])
                )
            )
    if "conversations" in content and character_ids:
        diagnostics.extend(
            _diagnose_conversations(
                root, content["conversations"], character_ids, events, placements
            )
        )
    return diagnostics


def _diagnose_conversations(
    root: Path,
    path: Path,
    character_ids: tuple[str, ...],
    events: tuple | None,
    placements: PlacementRepository | None,
) -> list[Diagnostic]:
    relative = _relative(root, path)
    event_ids = tuple(event.id for event in events) if events is not None else ()
    repository = ConversationRepository(path, character_ids, (*character_ids, "both"), event_ids)
    diagnostics = [
        Diagnostic(WARNING, "conversation_dropped", problem, relative)
        for problem in repository.load_problems()
    ]
    if placements is not None:
        available = set(placements.tags())
        used = {
            step["tag"]
            for conversation in repository.load()
            for step in conversation.steps
            if step["type"] in OBJECT_STEP_TYPES
        }
        for tag in sorted(used - available):
            diagnostics.append(
                Diagnostic(
                    WARNING,
                    "conversation_tag_missing",
                    f"会話が使うタグ「{tag}」が、配置物にありません",
                    relative,
                )
            )
    return diagnostics


# {
#   責務: [
#     summarize: 診断の件数を重大度ごとに数える
#   ]
#   引数: [
#     diagnostics: 診断の一覧
#   ]
#   戻り値: [
#     counts: 重大度 → 件数
#   ]
# }
def summarize(diagnostics: list[Diagnostic]) -> dict[str, int]:
    return {
        severity: sum(1 for d in diagnostics if d.severity == severity) for severity in SEVERITIES
    }


# {
#   責務: [
#     to_json: 診断の一覧を、CLI・自動評価が読むJSON文字列にする
#   ]
#   処理: [
#     1: summarize で重大度ごとの件数を作る
#     2: 件数と診断の一覧を ensure_ascii=False の整形済みJSONにする
#   ]
#   引数: [
#     diagnostics: 診断の一覧
#   ]
#   戻り値: [
#     text: 整形したJSON文字列
#   ]
# }
def to_json(diagnostics: list[Diagnostic]) -> str:
    """CLI・自動評価・他の言語の実装が読む、診断のJSON。"""
    return json.dumps(
        {"counts": summarize(diagnostics), "diagnostics": [d.__dict__ for d in diagnostics]},
        ensure_ascii=False,
        indent=2,
    )
