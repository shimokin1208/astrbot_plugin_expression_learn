"""Render and parse the expression-learning archive text."""

from __future__ import annotations

import json
import re

from .profile import make_rule, new_profile, now_text, recompute, touch

_SECTION = re.compile(r"(?=【[一二三四五六七]、)")
_META = re.compile(
    r"类型\s*=\s*([A-Za-z_]+)\s+意向\s*=\s*([A-Za-z_]+)\s+证据\s*=\s*(\d+)\s+使用\s*=\s*(\d+)\s+审核\s*=\s*([A-Za-z_]+)"
)
_SCENE = re.compile(
    r"^-\s*\[(?P<key>[^\]]+)\]\s*(?P<label>.+?)\s*\|\s*场景\s+(?P<scene>\w+)\s*\|\s*证据\s+(?P<evidence>\d+)\s*条\s*\|\s*置信\s+(?P<confidence>[0-9.]+)\s*\|\s*状态\s+(?P<state>\w+)\s*$"
)


def _field(lines: list[str], prefix: str) -> str:
    for line in lines:
        stripped = line.strip()
        for mark in (prefix + ":", prefix + "："):
            if stripped.startswith(mark):
                return stripped[len(mark):].strip()
    return ""


def _parse_numbered(section: str, default_state: str) -> list[dict]:
    body = section.strip()
    if not body:
        return []
    chunks = re.split(r"\n(?=\d{1,3}\.\s)", body)
    rules = []
    for chunk in chunks:
        lines = [line for line in chunk.splitlines() if line.strip()]
        if not lines:
            continue
        head = re.match(r"\d{1,3}\.\s*(.+)", lines[0].strip())
        if not head:
            continue
        meta = ""
        for line in lines:
            if "类型=" in line and "意向=" in line:
                meta = line.strip()
                break
        found = _META.search(meta)
        kind, intent, evidence, used, state = "style", "casual", 1, 0, default_state
        if found:
            kind, intent, evidence, used, state = found.groups()
            evidence = int(evidence)
            used = int(used)
        if state == "adopted":
            state = "approved"
        rules.append(make_rule(
            kind=kind,
            situation=head.group(1).strip(),
            pattern=_field(lines, "模式"),
            instruction=_field(lines, "用法"),
            avoid=_field(lines, "避免"),
            intent=intent,
            state=state,
            evidence_count=evidence,
            use_count=used,
            confidence=min(0.95, 0.45 + 0.08 * int(evidence)),
        ))
    return rules


def _parse_pipes(section: str, state: str, marker: str | None = None) -> list[dict]:
    rules = []
    for raw in section.splitlines():
        line = raw.strip()
        if not line or line.startswith("【"):
            continue
        if marker:
            if marker not in line:
                continue
            line = line.split(marker, 1)[1].strip()
        elif line.startswith("-"):
            line = line.lstrip("-").strip()
        else:
            continue
        if not line:
            continue
        if "|" in line:
            left, right = line.split("|", 1)
        else:
            left, right = line, ""
        situation = left.strip(" 。.")
        pattern = right.strip()
        rules.append(make_rule(
            kind="style",
            situation=situation,
            pattern=pattern if len(pattern) <= 80 else "",
            instruction=pattern or situation,
            state=state,
            evidence_count=1,
            confidence=0.55 if state == "pending" else 0.4,
            intent="casual",
        ))
    return rules


def _split_sections(text: str) -> tuple[str, dict[str, str]]:
    parts = _SECTION.split(text)
    header = parts[0]
    sections: dict[str, str] = {}
    for part in parts[1:]:
        match = re.match(r"【([一二三四五六七])、[^\n]*\n(.*)", part, re.S)
        if match:
            sections[match.group(1)] = match.group(2)
    return header, sections


def parse_archive(text: str, *, user_id: str = "", user_name: str = "") -> dict:
    header, sections = _split_sections(text)
    title = ""
    archive_user = ""
    head = re.search(r"^(.+?)\s·\s*表达学习档案（用户\s*([^）\n]+)）", header, re.M)
    if head:
        title = head.group(1).strip()
        archive_user = head.group(2).strip()
    tags = []
    gear = ""
    style = re.search(r"style\s*标签\s*[:：]\s*([^|\n]+)\|\s*当前表达档位\s*[:：]\s*(\S+)", header)
    if style:
        tags = [item.strip() for item in re.split(r"[，,、]", style.group(1)) if item.strip()]
        gear = style.group(2).strip()
    profile = new_profile(user_id or archive_user or "imported", user_name)
    profile["title"] = title
    profile["archive_user"] = archive_user
    profile["style_tags"] = tags[:8]
    if gear:
        profile["gear"] = gear
        profile["gear_locked"] = True
    injected = re.search(r'"injected_count"\s*:\s*(\d+)', header)
    positive = re.search(r'"feedback_positive"\s*:\s*(\d+)', header)
    if injected:
        profile["stats"]["injected_count"] = int(injected.group(1))
    if positive:
        profile["stats"]["feedback_positive"] = int(positive.group(1))

    scene_rules = []
    for raw in (sections.get("二") or "").splitlines():
        line = raw.strip()
        match = _SCENE.match(line)
        if not match:
            continue
        state = match.group("state")
        if state == "adopted":
            state = "approved"
        scene_rules.append({
            "key": match.group("key").strip(),
            "label": match.group("label").strip(),
            "scene": match.group("scene").strip(),
            "evidence": int(match.group("evidence")),
            "confidence": float(match.group("confidence")),
            "state": state,
            "instruction": "",
            "flags": [part for part in match.group("key").split(":")[-1].split(".") if part and part != "scene"],
        })
    instructions = re.findall(r"指令\s*[:：]\s*(.+)", sections.get("二") or "")
    for rule, instruction in zip(scene_rules, instructions):
        rule["instruction"] = instruction.strip()
    profile["scene_rules"] = scene_rules

    numbered_pending = _parse_numbered(sections.get("四") or "", "pending")
    if numbered_pending:
        pending = numbered_pending
    else:
        pending = _parse_pipes(sections.get("四") or "", "pending")
    rejected = _parse_pipes(sections.get("五") or "", "rejected", marker="→")
    if not rejected:
        rejected = _parse_numbered(sections.get("五") or "", "rejected")
    approved = _parse_numbered(sections.get("三") or "", "approved")
    claimed = {}
    for key, pattern in (
        ("approved", r"learned_rules\s*\((\d+)\s*条\)"),
        ("pending", r"pending_rules:\s*(\d+)\s*条"),
        ("rejected", r"rejected_rules:\s*(\d+)\s*条"),
    ):
        found = re.search(pattern, text)
        if found:
            claimed[key] = int(found.group(1))
    profile["claimed_counts"] = claimed
    profile["rules"] = approved + pending + rejected

    for raw in (sections.get("七") or "").splitlines():
        line = raw.strip()
        if line.startswith("-"):
            phrase = line.lstrip("-").strip()
            if phrase:
                profile["samples"].append({"text": phrase[:180], "at": now_text(), "imported": True})
    recompute(profile, keep_scene_instructions=True)
    # Imported scene instructions win over the generic rebuild.
    if scene_rules:
        by_scene = {item["scene"]: item for item in scene_rules}
        for item in profile["scene_rules"]:
            old = by_scene.get(item["scene"])
            if not old:
                continue
            if old.get("instruction"):
                item["instruction"] = old["instruction"]
            item["state"] = old.get("state") or item["state"]
            item["key"] = old.get("key") or item["key"]
            if old.get("evidence"):
                item["evidence"] = old["evidence"]
            if old.get("confidence"):
                item["confidence"] = old["confidence"]
    touch(profile)
    return profile


def _rule_block(index: int, rule: dict) -> str:
    return "\n".join([
        f"{index:02d}. {rule.get('situation') or '（未写情境）'}",
        f"    模式: {rule.get('pattern') or '—'}",
        f"    用法: {rule.get('instruction') or '—'}",
        f"    类型={rule.get('kind') or 'style'} 意向={rule.get('intent') or 'casual'} "
        f"证据={int(rule.get('evidence_count') or 0)} 使用={int(rule.get('use_count') or 0)} "
        f"审核={rule.get('state') or 'pending'} 建={rule.get('created_at') or ''}",
        f"    避免: {rule.get('avoid') or '—'}",
    ])


def render_archive(profile: dict) -> str:
    title = profile.get("title") or "表达学习"
    user = profile.get("archive_user") or profile.get("user_id") or ""
    tags = "，".join(profile.get("style_tags") or []) or "（还没归纳）"
    samples = profile.get("samples") or []
    fingerprint = profile.get("fingerprint") or {"short_ratio": 0, "feature_counts": {}}
    short_count = int((fingerprint.get("feature_counts") or {}).get("short") or 0)
    approved = [item for item in profile.get("rules") or [] if item.get("state") == "approved"]
    pending = [item for item in profile.get("rules") or [] if item.get("state") == "pending"]
    rejected = [item for item in profile.get("rules") or [] if item.get("state") == "rejected"]
    stats = profile.get("stats") or {}
    last = stats.get("last_injection") or {}
    lines = [
        f"{title} · 表达学习档案（用户 {user}）",
        "=" * 56,
        f"更新时间: {profile.get('updated_at') or now_text()}",
        f"style 标签: {tags}   |  当前表达档位: {profile.get('gear') or 'neutral'}",
        f"样本数: {len(samples)}  模式数: {len(profile.get('rules') or [])}  短句数: {short_count}",
        f"最近注入: {(last or {}).get('at') or '还没有'}   已用次数: {json.dumps({'injected_count': int(stats.get('injected_count') or 0), 'feedback_positive': int(stats.get('feedback_positive') or 0), 'feedback_negative': int(stats.get('feedback_negative') or 0), 'last_injection': last or {}}, ensure_ascii=False)}",
        "",
        "【一、风格指纹 style_fingerprint】",
        json.dumps(fingerprint, ensure_ascii=False, indent=2),
        "",
        f"【二、场景规则 expression_rules ({len(profile.get('scene_rules') or [])} 条)】",
    ]
    for rule in profile.get("scene_rules") or []:
        lines.append(
            f"- [{rule.get('key')}] {rule.get('label')} | 场景 {rule.get('scene')} | "
            f"证据 {int(rule.get('evidence') or 0)} 条 | 置信 {rule.get('confidence') or 0} | 状态 {rule.get('state')}"
        )
        lines.append(f"   指令: {rule.get('instruction') or ''}")
    lines.append("")
    lines.append(f"【三、已学习规则 learned_rules ({len(approved)} 条)】")
    for index, rule in enumerate(approved, 1):
        lines.append(_rule_block(index, rule))
        lines.append("")
    lines.append(f"【四、待审核 pending_rules: {len(pending)} 条】")
    for index, rule in enumerate(pending, 1):
        lines.append(_rule_block(index, rule))
        lines.append("")
    lines.append(f"【五、被拒 rejected_rules: {len(rejected)} 条 | 撤销 revoked_rules: 0 条】")
    for rule in rejected:
        right = rule.get("pattern") or rule.get("instruction") or ""
        lines.append(f"  拒绝 → {rule.get('situation') or '（未写情境）'} | {right}")
    lines.append("")
    lines.append("【六、标点与结尾统计】")
    lines.append("标点: " + json.dumps(profile.get("punctuation") or {}, ensure_ascii=False))
    lines.append("结尾: " + json.dumps(profile.get("endings") or [], ensure_ascii=False))
    lines.append("")
    lines.append("【七、原句样本 recent_phrases】")
    for item in samples[-80:]:
        lines.append(f"- {item.get('text')}")
    lines.append("")
    return "\n".join(lines)


def split_text(text: str, size: int = 3200) -> list[str]:
    if len(text) <= size:
        return [text]
    chunks = []
    current = []
    length = 0
    for line in text.splitlines(keepends=True):
        if length + len(line) > size and current:
            chunks.append("".join(current).strip())
            current = []
            length = 0
        current.append(line)
        length += len(line)
    if current:
        chunks.append("".join(current).strip())
    return [item for item in chunks if item]


def summary(profile: dict) -> str:
    approved = sum(1 for item in profile.get("rules") or [] if item.get("state") == "approved")
    pending = sum(1 for item in profile.get("rules") or [] if item.get("state") == "pending")
    rejected = sum(1 for item in profile.get("rules") or [] if item.get("state") == "rejected")
    tags = "，".join(profile.get("style_tags") or []) or "还没写"
    last = (profile.get("stats") or {}).get("last_injection") or {}
    inject = "开" if profile.get("inject_enabled", True) else "关"
    title = profile.get("title") or "表达学习"
    return "\n".join([
        f"{title} · 表达学习",
        f"样本 {len(profile.get('samples') or [])} · 已采纳 {approved} · 待审 {pending} · 已拒 {rejected}",
        f"档位 {profile.get('gear') or 'neutral'} · 标签 {tags}",
        f"注入 {inject} · 最近注入 {(last or {}).get('at') or '还没有'}",
        "说「表达 帮助」看怎么审、怎么纠正。",
    ])
