"""Per-person expression profile."""

from __future__ import annotations

import hashlib
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from .fingerprint import analyze, refresh_scene_rules

try:
    TZ = ZoneInfo("Asia/Hong_Kong")
except Exception:
    TZ = None

INTENTS = {
    "acknowledgement", "question", "request", "help", "comfort", "play", "tease",
    "intimacy", "boundary", "emotion", "casual", "proactive", "any",
}
KINDS = {"style", "grammar"}
STATES = {"pending", "approved", "rejected"}


def now_text() -> str:
    current = datetime.now(TZ) if TZ else datetime.now()
    return current.strftime("%Y-%m-%d %H:%M")


def now_stamp() -> str:
    current = datetime.now(TZ) if TZ else datetime.now()
    return current.isoformat(timespec="seconds")


def new_profile(user_id: str, user_name: str = "") -> dict:
    return {
        "version": 1,
        "user_id": str(user_id),
        "user_name": user_name or "",
        "title": "",
        "updated_at": now_text(),
        "style_tags": [],
        "gear": "neutral",
        "gear_locked": False,
        "inject_enabled": True,
        "samples": [],
        "rules": [],
        "scene_rules": [],
        "banned": [],
        "stats": {
            "injected_count": 0,
            "feedback_positive": 0,
            "feedback_negative": 0,
            "last_injection": None,
            "last_learn_at": "",
        },
        "import_buffer": None,
    }


def rule_id(kind: str, pattern: str, situation: str) -> str:
    raw = f"{kind}|{(pattern or '').strip()}|{(situation or '').strip()}".encode("utf-8")
    return hashlib.sha1(raw).hexdigest()[:12]


def clip(text: str, limit: int) -> str:
    text = " ".join((text or "").split())
    return text[:limit].strip()


def make_rule(
    *,
    kind: str = "style",
    situation: str = "",
    pattern: str = "",
    instruction: str = "",
    avoid: str = "",
    scene: str = "any",
    intent: str = "casual",
    state: str = "pending",
    evidence_count: int = 1,
    use_count: int = 0,
    confidence: float = 0.6,
    evidence: list | None = None,
    created_at: str = "",
) -> dict:
    kind = kind if kind in KINDS else "style"
    intent = intent if intent in INTENTS else "casual"
    state = state if state in STATES else "pending"
    situation = clip(situation, 240)
    pattern = clip(pattern, 500)
    instruction = clip(instruction, 800)
    avoid = clip(avoid, 400)
    try:
        confidence = float(confidence)
    except (TypeError, ValueError):
        confidence = 0.6
    confidence = max(0.0, min(1.0, confidence))
    return {
        "id": rule_id(kind, pattern or situation, situation),
        "state": state,
        "kind": kind,
        "scene": scene or "any",
        "intent": intent,
        "situation": situation,
        "pattern": pattern,
        "instruction": instruction,
        "avoid": avoid,
        "evidence_count": max(0, int(evidence_count or 0)),
        "use_count": max(0, int(use_count or 0)),
        "confidence": round(confidence, 3),
        "evidence": [clip(item, 180) for item in (evidence or []) if isinstance(item, str) and item.strip()][:8],
        "created_at": created_at or now_text(),
        "updated_at": now_text(),
        "last_used_at": "",
        "negative": 0,
        "positive": 0,
    }


def touch(profile: dict) -> None:
    profile["updated_at"] = now_text()


def add_sample(profile: dict, text: str, *, max_samples: int = 200, max_chars: int = 180) -> bool:
    cleaned = clip(text, max_chars)
    if len(cleaned) < 1:
        return False
    existing = {item.get("text") for item in profile.get("samples") or []}
    if cleaned in existing:
        return False
    profile.setdefault("samples", []).append({"text": cleaned, "at": now_text()})
    overflow = len(profile["samples"]) - max_samples
    if overflow > 0:
        del profile["samples"][:overflow]
    recompute(profile)
    return True


def sample_texts(profile: dict) -> list[str]:
    return [item.get("text", "") for item in profile.get("samples") or [] if item.get("text")]


def recompute(profile: dict, *, keep_scene_instructions: bool = True) -> None:
    analysis = analyze(sample_texts(profile))
    profile["fingerprint"] = analysis["fingerprint"]
    profile["punctuation"] = analysis["punctuation"]
    profile["endings"] = analysis["endings"]
    profile["scene_rules"] = refresh_scene_rules(profile, analysis, keep_scene_instructions)
    if not profile.get("gear_locked"):
        guessed = analysis["gear"]
        if guessed != "neutral" or not profile.get("gear"):
            profile["gear"] = guessed or profile.get("gear") or "neutral"
    touch(profile)


def rules_by_state(profile: dict, state: str) -> list[dict]:
    return [item for item in profile.get("rules") or [] if item.get("state") == state]


def find_rule(profile: dict, token: str, *, state: str | None = None) -> dict | None:
    token = (token or "").strip().lstrip("#")
    if not token:
        return None
    pool = profile.get("rules") or []
    if state:
        pool = [item for item in pool if item.get("state") == state]
    if token.isdigit():
        index = int(token)
        if 1 <= index <= len(pool):
            return pool[index - 1]
        return None
    token = token.lower()
    for item in pool:
        if str(item.get("id", "")).lower().startswith(token):
            return item
    return None


def upsert_rule(profile: dict, rule: dict, *, max_rules: int = 160) -> str:
    """Insert or merge by id. Returns added|merged."""
    rules = profile.setdefault("rules", [])
    for current in rules:
        if current.get("id") == rule.get("id"):
            for key in ("situation", "pattern", "instruction", "avoid", "kind", "scene", "intent"):
                if rule.get(key):
                    current[key] = rule[key]
            current["evidence_count"] = max(int(current.get("evidence_count") or 0), int(rule.get("evidence_count") or 0))
            current["use_count"] = max(int(current.get("use_count") or 0), int(rule.get("use_count") or 0))
            current["confidence"] = max(float(current.get("confidence") or 0), float(rule.get("confidence") or 0))
            seen = list(current.get("evidence") or [])
            for quote in rule.get("evidence") or []:
                if quote not in seen:
                    seen.append(quote)
            current["evidence"] = seen[:8]
            if rule.get("state") and current.get("state") != "rejected":
                current["state"] = rule["state"]
            current["updated_at"] = now_text()
            touch(profile)
            return "merged"
    rules.append(rule)
    _trim_rules(profile, max_rules)
    touch(profile)
    return "added"


def set_state(profile: dict, rule: dict, state: str) -> None:
    rule["state"] = state if state in STATES else rule.get("state")
    rule["updated_at"] = now_text()
    touch(profile)


def _trim_rules(profile: dict, max_rules: int) -> None:
    rules = profile.get("rules") or []
    if len(rules) <= max_rules:
        return
    rejected = [item for item in rules if item.get("state") == "rejected"]
    pending = [item for item in rules if item.get("state") == "pending"]
    approved = [item for item in rules if item.get("state") == "approved"]
    while len(rejected) + len(pending) + len(approved) > max_rules and rejected:
        rejected.pop(0)
    while len(rejected) + len(pending) + len(approved) > max_rules and pending:
        pending.pop(0)
    profile["rules"] = approved + pending + rejected


def add_ban(profile: dict, phrase: str) -> str:
    cleaned = clip(phrase, 32)
    if not cleaned:
        return ""
    banned = profile.setdefault("banned", [])
    if cleaned not in banned:
        banned.append(cleaned)
    if len(banned) > 40:
        del banned[:-40]
    for rule in profile.get("rules") or []:
        blob = f"{rule.get('pattern', '')}{rule.get('instruction', '')}{rule.get('situation', '')}"
        if cleaned and cleaned in blob and rule.get("state") != "rejected":
            rule["state"] = "rejected"
            note = f"对方明确不要说「{cleaned}」。"
            if note not in (rule.get("avoid") or ""):
                rule["avoid"] = clip((rule.get("avoid") or "") + note, 400)
    touch(profile)
    return cleaned


_WORD = re.compile(r"^[\w\u3400-\u9fff]{1,16}$")


def forbid_phrase(text: str) -> str:
    """Pull a banned word out of an explicit correction. Empty if this isn't one."""
    raw = text.strip()
    quoted = re.search(r"(?:不要说|不许说|别说|不要用|不许用)\s*[「『“\"']([^」』”\"'\n]{1,16})[」』”\"']", raw)
    if quoted:
        return quoted.group(1).strip()
    marked = re.search(r"(?:不许说|不要说|别再说)\s*([^，。！？\s]{1,12}?)(?:这个词|这样的字眼|这种话|这种说法)", raw)
    if marked:
        return marked.group(1).strip("的了啊呀 ")
    bare = re.search(r"^(?:不许说|不要说|别说)\s*[「『“\"']?([^」』”\"'\n，。]{1,12})", raw)
    if bare:
        phrase = bare.group(1).strip()
        if _WORD.match(phrase) and phrase not in {"那么", "这么", "这样", "那样", "这个"}:
            return phrase
    return ""
