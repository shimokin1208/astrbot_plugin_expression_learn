"""Dashboard review actions. No AstrBot imports."""

from __future__ import annotations

import json
import re

from .profile import clip, new_profile, set_state, touch

_FIELDS = ("situation", "pattern", "instruction", "avoid", "intent", "kind", "scene")
_LIMITS = {
    "situation": 240,
    "pattern": 500,
    "instruction": 800,
    "avoid": 400,
    "intent": 32,
    "kind": 16,
    "scene": 32,
}


def _counts(profile: dict) -> dict:
    rules = profile.get("rules") or []
    return {
        "pending": sum(1 for item in rules if item.get("state") == "pending"),
        "approved": sum(1 for item in rules if item.get("state") == "approved"),
        "rejected": sum(1 for item in rules if item.get("state") == "rejected"),
        "samples": len(profile.get("samples") or []),
        "scenes": len(profile.get("scene_rules") or []),
    }


def _rule_view(rule: dict, index: int) -> dict:
    return {
        "index": index,
        "id": rule.get("id") or "",
        "state": rule.get("state") or "pending",
        "kind": rule.get("kind") or "style",
        "scene": rule.get("scene") or "any",
        "intent": rule.get("intent") or "casual",
        "situation": rule.get("situation") or "",
        "pattern": rule.get("pattern") or "",
        "instruction": rule.get("instruction") or "",
        "avoid": rule.get("avoid") or "",
        "evidence_count": int(rule.get("evidence_count") or 0),
        "use_count": int(rule.get("use_count") or 0),
        "confidence": rule.get("confidence") or 0,
        "evidence": list(rule.get("evidence") or [])[:12],
        "negative": int(rule.get("negative") or 0),
        "positive": int(rule.get("positive") or 0),
        "updated_at": rule.get("updated_at") or "",
    }


def profile_card(profile: dict) -> dict:
    counts = _counts(profile)
    sample_count = counts.pop("samples")
    return {
        "user_id": profile.get("user_id") or "",
        "user_name": profile.get("user_name") or "",
        "title": profile.get("title") or "",
        "gear": profile.get("gear") or "neutral",
        "style_tags": list(profile.get("style_tags") or []),
        "inject_enabled": bool(profile.get("inject_enabled", True)),
        "updated_at": profile.get("updated_at") or "",
        "sample_count": sample_count,
        **counts,
    }


def list_profiles(store) -> list[dict]:
    cards = []
    for path in sorted(store.users.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(data, dict) and data.get("version") == 1:
            cards.append(profile_card(data))
    cards.sort(key=lambda item: (-item["pending"], item.get("updated_at") or ""))
    return cards


def profile_detail(store, user_id: str, state: str = "") -> dict | None:
    path = store.path_for(user_id)
    if not path.exists():
        return None
    profile = store.load(user_id)
    if profile.get("user_id") != str(user_id) and not path.exists():
        return None
    # load() invents an empty profile when the id was sanitized to a new file.
    if not path.exists():
        return None
    wanted = state if state in {"pending", "approved", "rejected"} else ""
    rules = []
    for index, rule in enumerate(profile.get("rules") or [], 1):
        if wanted and rule.get("state") != wanted:
            continue
        rules.append(_rule_view(rule, index))
    samples = [item.get("text") or "" for item in (profile.get("samples") or [])[-12:]]
    return {
        **profile_card(profile),
        "rules": rules,
        "scene_rules": list(profile.get("scene_rules") or []),
        "banned": list(profile.get("banned") or []),
        "recent_samples": samples,
        "fingerprint": profile.get("fingerprint") or {},
    }


def _find(profile: dict, rule_id: str) -> dict | None:
    for rule in profile.get("rules") or []:
        if rule.get("id") == rule_id:
            return rule
    return None


def apply_review(store, payload: dict) -> dict:
    if not isinstance(payload, dict):
        return {"error": "请求不对"}
    user_id = str(payload.get("user_id") or "").strip()
    if not user_id or not store.path_for(user_id).exists():
        return {"error": "没有这份档案"}
    profile = store.load(user_id)
    action = str(payload.get("action") or "").strip()
    if action in {"approve_scene", "reset_scene"}:
        target = "approved" if action == "approve_scene" else "pending"
        scene = str(payload.get("scene") or "")
        changed = 0
        for rule in profile.get("scene_rules") or []:
            if scene and rule.get("scene") != scene:
                continue
            rule["state"] = target
            changed += 1
        touch(profile)
        store.save(profile)
        return {"ok": True, "changed": changed, "profile": profile_detail(store, user_id)}
    if action == "approve_pending":
        changed = 0
        for rule in profile.get("rules") or []:
            if rule.get("state") == "pending":
                set_state(profile, rule, "approved")
                changed += 1
        store.save(profile)
        return {"ok": True, "changed": changed, "profile": profile_detail(store, user_id)}
    ids = payload.get("rule_ids")
    if not isinstance(ids, list) or not ids:
        single = str(payload.get("rule_id") or "").strip()
        ids = [single] if single else []
    ids = [str(item) for item in ids if str(item).strip()]
    if not ids:
        return {"error": "没有指定说法"}
    if action not in {"approve", "reject", "save"}:
        return {"error": "不认识这个操作"}
    changed = 0
    missing = []
    for rule_id in ids:
        rule = _find(profile, rule_id)
        if rule is None:
            missing.append(rule_id)
            continue
        if action == "approve":
            for key in _FIELDS:
                if key not in payload:
                    continue
                rule[key] = clip(str(payload.get(key) or ""), _LIMITS[key])
            if rule.get("kind") not in {"style", "grammar"}:
                rule["kind"] = "style"
            set_state(profile, rule, "approved")
        elif action == "reject":
            set_state(profile, rule, "rejected")
        else:
            for key in _FIELDS:
                if key not in payload:
                    continue
                rule[key] = clip(str(payload.get(key) or ""), _LIMITS[key])
            if rule.get("kind") not in {"style", "grammar"}:
                rule["kind"] = "style"
            rule["updated_at"] = profile.get("updated_at") or ""
            touch(profile)
            rule["updated_at"] = profile["updated_at"]
        changed += 1
    if changed:
        store.save(profile)
    if not changed:
        return {"error": "没找到这些说法"}
    return {
        "ok": True,
        "changed": changed,
        "missing": missing,
        "profile": profile_detail(store, user_id, str(payload.get("state") or "")),
    }


def import_archive(store, user_id: str, text: str, user_name: str = "") -> dict:
    from .ops import import_text

    body = str(text or "").strip()
    if not body:
        return {"error": "档案是空的"}
    if len(body) > 200_000:
        return {"error": "档案太长，超过 20 万字了"}
    found = re.search(r"表达学习档案（用户\s*([^\uff09\n]+)\uff09", body)
    guessed = found.group(1).strip() if found else ""
    user_id = str(user_id or "").strip() or guessed
    if not user_id:
        return {"error": "先填账号。档案标题里没有「用户 xxx」。"}
    if store.path_for(user_id).exists():
        profile = store.load(user_id, user_name)
    else:
        profile = new_profile(user_id, user_name)
    if user_name:
        profile["user_name"] = user_name
    note = import_text(profile, body)
    store.save(profile)
    return {"ok": True, "note": note, "profile": profile_detail(store, user_id)}
