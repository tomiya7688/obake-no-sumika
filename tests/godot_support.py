"""Use the launcher's Godot discovery; only an unconfigured absence is optional."""

from __future__ import annotations

import json
import os
from pathlib import Path

from engine.godot_runner import resolve_godot
from engine.project_creator import ProjectCreator
from tests.user_settings_support import ISOLATED_SETTINGS  # noqa: F401  利用者設定を一時フォルダーへ向ける


def create_godot_test_project(directory: Path, name: str) -> Path:
    """Create a separate project whose character IDs pass Godot launch preparation."""
    manifest = ProjectCreator().create_project(directory, name, "observation")
    characters_path = manifest.parent / "characters.json"
    data = json.loads(characters_path.read_text(encoding="utf-8"))
    for character, character_id in zip(data["characters"], ("kadoka", "maru"), strict=True):
        character["id"] = character_id
    characters_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return manifest


def find_test_godot() -> Path | None:
    """Return None when Godot is not installed, but fail on an invalid GODOT_BIN."""
    try:
        return resolve_godot(use_user_settings=False)
    except FileNotFoundError:
        if "GODOT_BIN" in os.environ:
            raise
        return None
