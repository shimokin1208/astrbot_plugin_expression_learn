"""JSON files, one person per file."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .profile import new_profile


def safe_id(user_id: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z_-]", "_", str(user_id or ""))[:80]
    return cleaned or "unknown"


class Store:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.users = self.root / "users"
        self.users.mkdir(parents=True, exist_ok=True)

    def path_for(self, user_id: str) -> Path:
        return self.users / f"{safe_id(user_id)}.json"

    def load(self, user_id: str, user_name: str = "") -> dict:
        path = self.path_for(user_id)
        if not path.exists():
            return new_profile(user_id, user_name)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return new_profile(user_id, user_name)
        if not isinstance(data, dict) or data.get("version") != 1:
            return new_profile(user_id, user_name)
        data.setdefault("user_id", str(user_id))
        if user_name and not data.get("user_name"):
            data["user_name"] = user_name
        data.setdefault("rules", [])
        data.setdefault("samples", [])
        data.setdefault("scene_rules", [])
        data.setdefault("banned", [])
        data.setdefault("stats", {})
        return data

    def save(self, profile: dict) -> None:
        user_id = str(profile.get("user_id") or "unknown")
        path = self.path_for(user_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(profile, ensure_ascii=False, indent=2)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(payload, encoding="utf-8")
        os.replace(temporary, path)
