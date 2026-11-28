"""Explicit corrections and short like/dislike of the last injection."""

from __future__ import annotations

import re

from .profile import add_ban, forbid_phrase, make_rule, now_text, set_state, touch

_NEGATIVE = re.compile(
    r"(别这么说|别这样说|别学我|别学这个|不像你|正常点说话|正常说话|好尬|太尬|太人机|太像\s*AI|太像ai|说话怎么.{0,4}怪)"
)
_POSITIVE = re.compile(
    r"(?:这样说|这个语气|你这么说|你这样说|这个说法).{0,8}(?:挺好|好|喜欢|自然|舒服|对味|可以)"
)


def feedback_kind(text: str) -> str:
    raw = text.strip()
    if not raw or len(raw) > 80:
        return ""
    if _NEGATIVE.search(raw):
        return "negative"
    if _POSITIVE.search(raw):
        return "positive"
    return ""


def apply_feedback(profile: dict, kind: str, *, window_ok: bool) -> dict:
    """Demote or reinforce rules from the last injection. No-op outside the window."""
    result = {"kind": kind, "updated": 0, "demoted": 0}
    if not window_ok or kind not in {"negative", "positive"}:
        return result
    stats = profile.setdefault("stats", {})
    last = stats.get("last_injection") or {}
    ids = set(last.get("rule_ids") or [])
    if not ids and kind == "negative":
        return result
    for rule in profile.get("rules") or []:
        if rule.get("id") not in ids:
            continue
        if kind == "positive":
            rule["positive"] = int(rule.get("positive") or 0) + 1
            rule["confidence"] = min(0.98, float(rule.get("confidence") or 0.6) + 0.03)
            result["updated"] += 1
        else:
            rule["negative"] = int(rule.get("negative") or 0) + 1
            result["updated"] += 1
            if rule["negative"] >= 2 and rule.get("state") != "rejected":
                set_state(profile, rule, "rejected")
                note = "连续被说这样讲不合适。"
                if note not in (rule.get("avoid") or ""):
                    rule["avoid"] = ((rule.get("avoid") or "") + note)[:400]
                result["demoted"] += 1
    if kind == "positive":
        stats["feedback_positive"] = int(stats.get("feedback_positive") or 0) + 1
    else:
        stats["feedback_negative"] = int(stats.get("feedback_negative") or 0) + 1
    stats["last_feedback"] = {"signal": kind, "at": now_text(), "updated": result["updated"], "demoted": result["demoted"]}
    touch(profile)
    return result


def apply_forbid(profile: dict, text: str) -> str:
    phrase = forbid_phrase(text)
    if not phrase:
        return ""
    add_ban(profile, phrase)
    rule = make_rule(
        kind="style",
        situation=f"对方明确不要使用「{phrase}」时",
        pattern=phrase,
        instruction=f"不要把「{phrase}」放进回复。对方点过一次就记住，不必反复确认。",
        avoid="任何主动发言都不要用这个说法。",
        scene="any",
        intent="boundary",
        state="approved",
        evidence_count=1,
        confidence=0.9,
        evidence=[text.strip()[:180]],
    )
    # The ban list already rejects rules containing the phrase; this rule is the
    # reminder itself, so keep it approved even though the phrase appears in it.
    rule["id"] = "ban-" + rule["id"][:8]
    existing = [item for item in profile.get("rules") or [] if item.get("id") == rule["id"]]
    if existing:
        existing[0]["state"] = "approved"
        existing[0]["evidence_count"] = int(existing[0].get("evidence_count") or 1) + 1
    else:
        profile.setdefault("rules", []).append(rule)
    touch(profile)
    return phrase
