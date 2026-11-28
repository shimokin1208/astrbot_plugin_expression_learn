"""Local speech stats. No model, no network."""

from __future__ import annotations

import re
from collections import Counter

SOFT_ENDING = re.compile(r"(嘛|呀|啦|哦|喔|捏|呢|哇|哒|咯|呗|嘿|~|～|…)$")
REDUP = re.compile(r"([\u4e00-\u9fff])\1")
REQUEST = re.compile(r"(帮我|给我|发我|发俩|能不能|可不可以|可以不可以|求你|求求|麻烦你|再说一遍|多写点)")
BOUNDARY = re.compile(r"(不要说|不许说|别说|别这么说|别这样说|不许套|不要这个)")
ACK = re.compile(r"^(嗯+|哦+|喔+|好+|行+|ok|OK|可以|知道了|收到|懂了)[!！。…~～]?$")
QUESTION_MARK = re.compile(r"[?？]")
PLAY = re.compile(r"(哈哈|嘿嘿|我去|草|离谱|啥玩意|叽里)")
EMOTION = re.compile(r"(好难受|好甜|好喜欢|好有感觉|无聊)")
INTIMACY = re.compile(r"(撒娇|亲亲|想你|陪我)")

SCENE_LABELS = {
    "casual": "普通闲聊",
    "question": "提问/追问",
    "request": "提出请求",
    "acknowledgement": "短确认",
}

SCENE_BASE = {
    "casual": "从当前话头直接接，不套客气开场。",
    "question": "先直接回应被问的那件事，再自然接下去，不绕成客服式解释。",
    "request": "先给明确答复或下一步，再补必要的一句。",
    "acknowledgement": "先用很短的口语接住，不把短确认扩成一段说明。",
}


def is_short(text: str) -> bool:
    return len(text.strip()) <= 12


def features_of(text: str) -> set[str]:
    raw = text.strip()
    found = set()
    if is_short(raw):
        found.add("short")
    if QUESTION_MARK.search(raw) or raw.endswith(("吗", "呢", "么")):
        found.add("question")
    if REDUP.search(raw):
        found.add("reduplication")
    if SOFT_ENDING.search(raw):
        found.add("soft_ending")
    return found


def classify_message(text: str) -> tuple[str, str]:
    """Return (scene, intent) for injection matching."""
    raw = text.strip()
    if ACK.match(raw):
        return "acknowledgement", "acknowledgement"
    if BOUNDARY.search(raw):
        scene = "question" if QUESTION_MARK.search(raw) else "casual"
        return scene, "boundary"
    if REQUEST.search(raw):
        return "request", "request"
    if QUESTION_MARK.search(raw) or (len(raw) <= 40 and raw.endswith(("吗", "呢", "么"))):
        intent = "question"
        if PLAY.search(raw):
            intent = "play"
        return "question", intent
    if INTIMACY.search(raw):
        return "casual", "intimacy"
    if EMOTION.search(raw):
        return "casual", "emotion"
    if PLAY.search(raw):
        return "casual", "play"
    if is_short(raw):
        return "acknowledgement", "acknowledgement"
    return "casual", "casual"


def _confidence(count: int, total: int) -> float:
    if total <= 0 or count <= 0:
        return 0.0
    base = min(0.95, 0.45 + count / max(total, 1))
    if count < 3:
        base = min(base, 0.57)
    return round(base, 2)


def scene_instruction(scene: str, flags: set[str], previous: str = "") -> str:
    if previous.strip():
        return previous.strip()
    extra = []
    if "soft_ending" in flags:
        extra.append("收尾可以放轻一点，不必强行加语气词。")
    if "reduplication" in flags:
        extra.append("亲近轻松的话题里可偶尔用一个自然叠词，不要生造。")
    if "short" in flags and scene != "request":
        extra.append("能一句说完就别拆成小作文。")
    return SCENE_BASE.get(scene, SCENE_BASE["casual"]) + "".join(extra)


def analyze(samples: list[str]) -> dict:
    texts = [item.strip() for item in samples if isinstance(item, str) and item.strip()]
    total = len(texts)
    counts: Counter[str] = Counter()
    by_scene: dict[str, list[str]] = {name: [] for name in SCENE_LABELS}
    punct = Counter()
    endings = []
    for text in texts:
        flags = features_of(text)
        counts.update(flags)
        scene, _intent = classify_message(text)
        if scene not in by_scene:
            scene = "casual"
        by_scene[scene].append(text)
        for mark in "？。！～~，":
            n = text.count(mark)
            if n:
                punct[mark] += n
        endings.append(text[-8:])
    short_ratio = round(counts["short"] / total, 2) if total else 0.0
    fingerprint = {
        "short_ratio": short_ratio,
        "feature_counts": {
            "question": counts["question"],
            "reduplication": counts["reduplication"],
            "short": counts["short"],
            "soft_ending": counts["soft_ending"],
        },
    }
    scene_stats = {}
    for scene, rows in by_scene.items():
        flags: set[str] = set()
        for row in rows:
            flags |= features_of(row)
        notable = [name for name in ("soft_ending", "reduplication", "short") if name in flags]
        scene_stats[scene] = {
            "count": len(rows),
            "flags": notable,
            "confidence": _confidence(len(rows), total),
        }
    gear = infer_gear(fingerprint, total)
    return {
        "sample_count": total,
        "short_count": counts["short"],
        "fingerprint": fingerprint,
        "punctuation": dict(punct),
        "endings": endings[-80:],
        "scene_stats": scene_stats,
        "gear": gear,
    }


def infer_gear(fingerprint: dict, total: int) -> str:
    if total < 6:
        return "neutral"
    counts = fingerprint.get("feature_counts") or {}
    soft = int(counts.get("soft_ending") or 0) + int(counts.get("reduplication") or 0)
    if soft / total >= 0.18:
        return "affectionate"
    if float(fingerprint.get("short_ratio") or 0) >= 0.55:
        return "plain"
    return "neutral"


def refresh_scene_rules(profile: dict, analysis: dict, keep_instructions: bool = True) -> list[dict]:
    """Rebuild scene-level guidance. Imported instructions stay unless empty."""
    previous = {item.get("scene"): item for item in profile.get("scene_rules") or [] if item.get("scene")}
    rules = []
    for scene, label in SCENE_LABELS.items():
        stat = (analysis.get("scene_stats") or {}).get(scene) or {}
        count = int(stat.get("count") or 0)
        if count <= 0 and scene not in previous:
            continue
        old = previous.get(scene) or {}
        flags = set(stat.get("flags") or old.get("flags") or [])
        instruction = scene_instruction(scene, flags, old.get("instruction", "") if keep_instructions else "")
        key_flags = ".".join(stat.get("flags") or old.get("flags") or []) or "scene"
        rules.append({
            "key": f"{scene}:{key_flags}",
            "label": label,
            "scene": scene,
            "evidence": count or int(old.get("evidence") or 0),
            "confidence": stat.get("confidence") if count else old.get("confidence") or 0,
            "state": old.get("state") or ("approved" if count >= 8 else "pending"),
            "instruction": instruction,
            "flags": list(stat.get("flags") or old.get("flags") or []),
        })
    return rules
