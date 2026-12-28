from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass
from pathlib import Path

from .project_diagnostics import ERROR, diagnose_project

TEMPLATE_SCHEMA_VERSION = 1
DEFAULT_TEMPLATE_ID = "minimal"
DEFAULT_TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"
NAME_PLACEHOLDER = "{{name}}"
# 既定テンプレートのゲーム本体。起動の単体テストが同じ文面を読み込む
STARTER_GAME = (DEFAULT_TEMPLATES_DIR / DEFAULT_TEMPLATE_ID / "files" / "game.py").read_text(
    encoding="utf-8"
)


# {
#   責務: [
#     TemplateError: テンプレートの定義が壊れている、または見つからない時の例外を表す
#   ]
#   フィールド: []
#   補足: [
#     独自のフィールドは持たない。説明文は ValueError と同じく str(error) で得る
#   ]
# }
class TemplateError(ValueError):
    """テンプレートの定義が壊れている、または見つからない。"""


# {
#   責務: [
#     ProjectTemplate: 新規プロジェクトの雛形1つ分の説明と置き場所を持つ
#   ]
#   フィールド: [
#     id: テンプレートID（フォルダー名と一致）
#     label: 画面に表示する名前
#     description: 用途の短い説明
#     runtime: 必要なランタイム
#     root: テンプレートのフォルダー
#     directories: 作成時に空でも用意するフォルダー
#     text_files: プレースホルダー name を置換する対象ファイル（files からの相対パス）
#   ]
# }
@dataclass(frozen=True)
class ProjectTemplate:
    """
    {
      責務: [
        ProjectTemplate: 新規プロジェクトの雛形1つ分の説明と置き場所を保持する
      ]
      フィールド: [
        id: テンプレートID（フォルダー名と一致）
        label: 画面に表示する名前
        description: 用途の短い説明
        runtime: 必要なランタイム
        root: テンプレートのフォルダー
        directories: 作成時に空でも用意するフォルダー
        text_files: {{name}} を置換する対象ファイル（files からの相対パス）
      ]
    }
    """

    id: str
    label: str
    description: str
    runtime: str
    root: Path
    directories: tuple[str, ...]
    text_files: tuple[str, ...]


# {
#   責務: [
#     load_template: template.json を検証して ProjectTemplate に変換する
#   ]
#   処理: [
#     1: JSONを読み込む
#     2: schema_version・必須項目・IDとフォルダー名の一致・files の存在を検証する
#   ]
#   引数: [
#     template_root: テンプレートのフォルダー
#   ]
#   戻り値: [
#     template: 検証済みのテンプレート
#   ]
#   エラー: [
#     TemplateError: 定義が不正なとき
#   ]
# }
def load_template(template_root: Path) -> ProjectTemplate:
    definition_path = template_root / "template.json"
    try:
        raw = json.loads(definition_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise TemplateError(f"テンプレート定義を読めません: {definition_path}") from error
    if not isinstance(raw, dict) or raw.get("schema_version") != TEMPLATE_SCHEMA_VERSION:
        raise TemplateError(f"未対応のテンプレート形式です: {definition_path}")
    for key in ("id", "label", "description", "runtime"):
        if not isinstance(raw.get(key), str) or not raw[key].strip():
            raise TemplateError(f"{definition_path}: {key} が必要です")
    if raw["id"] != template_root.name:
        raise TemplateError(f"{definition_path}: id がフォルダー名と一致しません")
    if not (template_root / "files").is_dir():
        raise TemplateError(f"{template_root}: files フォルダーがありません")
    lists: dict[str, tuple[str, ...]] = {}
    for key in ("directories", "text_files"):
        values = raw.get(key, [])
        if not isinstance(values, list) or not all(isinstance(v, str) for v in values):
            raise TemplateError(f"{definition_path}: {key} は文字列の配列にしてください")
        for value in values:
            parts = Path(value).parts
            if Path(value).is_absolute() or ".." in parts:
                raise TemplateError(f"{definition_path}: {key} にフォルダー外の指定があります")
        lists[key] = tuple(values)
    for value in lists["text_files"]:
        if not (template_root / "files" / value).is_file():
            raise TemplateError(f"{definition_path}: text_files の {value} がありません")
    return ProjectTemplate(
        id=raw["id"],
        label=raw["label"],
        description=raw["description"],
        runtime=raw["runtime"],
        root=template_root,
        directories=lists["directories"],
        text_files=lists["text_files"],
    )


# {
#   責務: [
#     ProjectCreator: テンプレートの一覧取得と、テンプレートからの新規プロジェクト作成を担当する
#   ]
#   フィールド: [
#     templates_dir: テンプレートを置いたフォルダー
#   ]
# }
class ProjectCreator:
    """
    {
      責務: [
        ProjectCreator: テンプレートの一覧取得と、テンプレートからの新規プロジェクト作成を担当する
      ]
      フィールド: [
        templates_dir: テンプレートを置いたフォルダー
      ]
    }
    """

    def __init__(self, templates_dir: Path | None = None) -> None:
        self.templates_dir = templates_dir or DEFAULT_TEMPLATES_DIR

    # {
    #   責務: [
    #     list_templates: テンプレートフォルダーの中で template.json を持つテンプレートを一覧にする
    #   ]
    #   処理: [
    #     1: テンプレートフォルダーが無ければ TemplateError にする
    #     2: 名前順に並べ、template.json のあるフォルダーを load_template で読む
    #   ]
    #   引数: []
    #   戻り値: [
    #     templates: ProjectTemplate の一覧
    #   ]
    # }
    def list_templates(self) -> list[ProjectTemplate]:
        if not self.templates_dir.is_dir():
            raise TemplateError(f"テンプレートのフォルダーがありません: {self.templates_dir}")
        return [
            load_template(path)
            for path in sorted(self.templates_dir.iterdir())
            if (path / "template.json").is_file()
        ]

    # {
    #   責務: [
    #     get_template: IDでテンプレートを1件取り出す
    #   ]
    #   処理: [
    #     1: list_templates の結果から template.id が一致するものを探す
    #     2: 無ければ TemplateError にする
    #   ]
    #   引数: [
    #     template_id: テンプレートID
    #   ]
    #   戻り値: [
    #     template: 見つかったテンプレート
    #   ]
    # }
    def get_template(self, template_id: str) -> ProjectTemplate:
        for template in self.list_templates():
            if template.id == template_id:
                return template
        raise TemplateError(f"テンプレートが見つかりません: {template_id}")

    # {
    #   責務: [
    #     create_project: テンプレートをコピーし、プロジェクト名を埋めて新規プロジェクトを作る
    #   ]
    #   処理: [
    #     1: テンプレートを検証し、作成先が未使用か確認する
    #     2: files を丸ごとコピーし、directories を用意する
    #     3: text_files の {{name}} をプロジェクト名に置換する（JSONは文字列として安全にする）
    #     4: 作成直後に診断（マニフェストと内容の検証）を行い、エラーがあれば作ったフォルダーを消して失敗させる
    #   ]
    #   引数: [
    #     parent: 作成先の親フォルダー
    #     name: プロジェクト名
    #     template_id: 使うテンプレートID
    #   ]
    #   戻り値: [
    #     manifest_path: 作成した engine_project.json のパス
    #   ]
    #   副作用: [
    #     parent 配下にプロジェクトのフォルダーとファイルを作る
    #   ]
    #   エラー: [
    #     FileExistsError: 同名のプロジェクトがあるとき
    #     TemplateError: テンプレートが不正・不明なとき
    #   ]
    # }
    def create_project(
        self, parent: Path, name: str, template_id: str = DEFAULT_TEMPLATE_ID
    ) -> Path:
        template = self.get_template(template_id)
        project_name = self._clean_name(name)
        project_root = parent.resolve() / project_name
        if project_root.exists():
            raise FileExistsError(f"Project already exists: {project_root}")
        shutil.copytree(template.root / "files", project_root)
        manifest_path = project_root / "engine_project.json"
        try:
            for directory in template.directories:
                (project_root / directory).mkdir(parents=True, exist_ok=True)
            for relative in template.text_files:
                target = project_root / relative
                text = target.read_text(encoding="utf-8")
                value = name.strip()
                if target.suffix == ".json":
                    value = json.dumps(value, ensure_ascii=False)[1:-1]
                target.write_text(text.replace(NAME_PLACEHOLDER, value), encoding="utf-8")
            # 壊れた雛形のプロジェクトを残さないため、作成直後に通常の診断を通す
            errors = [item for item in diagnose_project(manifest_path) if item.severity == ERROR]
        except Exception:
            # 作成途中で失敗したら、このメソッドが作ったフォルダーだけを消す
            shutil.rmtree(project_root, ignore_errors=True)
            raise
        if errors:
            shutil.rmtree(project_root, ignore_errors=True)
            details = "; ".join(f"{item.code}: {item.message}" for item in errors)
            raise TemplateError(
                f"テンプレート {template_id} から作ったプロジェクトが検証に失敗しました: {details}"
            )
        return manifest_path

    def _clean_name(self, name: str) -> str:
        cleaned = re.sub(r'[<>:"/\\\\|?*]+', "_", name.strip())
        cleaned = cleaned.strip(" .")
        if not cleaned:
            raise ValueError("Project name is required")
        return cleaned
