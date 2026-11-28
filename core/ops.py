"""Command effects on a profile. Returns a reply string and a side flag."""

from __future__ import annotations

import json

from .archive import parse_archive, render_archive, split_text, summary
from .commands import HELP, parse_tokens
from .correct import apply_forbid
from .profile import (
    add_ban,
    add_sample,
    find_rule,
    new_profile,
    rules_by_state,
    set_state,
    touch,
)


def looks_like_archive(text: str) -> bool:
    head = (text or "")[:400]
    if "表达学习档案" in head:
        return True
    return "【三、已学习规则" in (text or "") and "模式:" in (text or "")


def import_text(profile: dict, text: str) -> str:
    parsed = parse_archive(text, user_id=profile.get("user_id", ""), user_name=profile.get("user_name", ""))
    keep_id = profile.get("user_id")
    keep_name = profile.get("user_name")
    parsed["user_id"] = keep_id
    parsed["user_name"] = keep_name or parsed.get("user_name")
    parsed["import_buffer"] = None
    profile.clear()
    profile.update(parsed)
    approved = len(rules_by_state(profile, "approved"))
    pending = len(rules_by_state(profile, "pending"))
    rejected = len(rules_by_state(profile, "rejected"))
    claimed = profile.get("claimed_counts") or {}
    note = ""
    gaps = []
    for key, label, actual in (("approved", "已采纳", approved), ("pending", "待审", pending), ("rejected", "已拒", rejected)):
        if key in claimed and claimed[key] != actual:
            gaps.append(f"{label}标题写 {claimed[key]}、正文 {actual}")
    if gaps:
        note = " 标题和正文条数不一致（" + "；".join(gaps) + "），按正文导入。"
    return (
        f"档案导入好了。已采纳 {approved}，待审 {pending}，已拒 {rejected}，"
        f"原句 {len(profile.get('samples') or [])}。"
        f"标题是「{profile.get('title') or '表达学习'}」。"
        f"待审的还不会进回复，说「表达 通过 全部」。场景习惯说「表达 通过场景」。"
        + note
    )


def handle_command(profile: dict, action: str, arg: str) -> dict:
    """Apply one command. Reply may be long; `parts` is already split."""
    action = (action or "").strip()
    if action in {"帮助", "help", "?", "？"}:
        return _ok(HELP)
    if action in {"summary", "状态", "摘要"}:
        return _ok(summary(profile))
    if action in {"档案", "全文", "archive"}:
        parts = split_text(render_archive(profile))
        return {"reply": parts[0], "parts": parts, "save": False}
    if action in {"场景", "场景规则"}:
        rows = profile.get("scene_rules") or []
        if not rows:
            return _ok("还没有场景习惯。多聊几句就会按闲聊、提问、请求、短确认自己归纳。")
        lines = []
        for index, rule in enumerate(rows, 1):
            lines.append(f"{index}. [{rule.get('state')}] {rule.get('label')} · {rule.get('instruction')}")
        lines.append("要启用：表达 通过场景")
        return _ok("\n".join(lines))
    if action in {"通过场景", "采纳场景"}:
        rows = profile.get("scene_rules") or []
        if not rows:
            return _ok("还没有场景习惯。")
        for rule in rows:
            rule["state"] = "approved"
        touch(profile)
        return _ok(f"已经启用 {len(rows)} 条场景习惯。对得上场景时会轻轻带上。")
    if action in {"待审", "pending"}:
        return _ok(_list_rules(rules_by_state(profile, "pending"), "还没有待审的说法。"))
    if action in {"已采纳", "采纳列表"}:
        return _ok(_list_rules(rules_by_state(profile, "approved"), "还没有已采纳的说法。"))
    if action in {"通过", "采纳", "approve"}:
        return _ok(_set_many(profile, arg or "", "pending", "approved", "采纳"))
    if action in {"拒绝", "reject"}:
        return _ok(_set_many(profile, arg or "", "pending", "rejected", "拒绝"))
    if action in {"停用", "disable"}:
        return _ok(_set_many(profile, arg or "", "approved", "rejected", "停用"))
    if action in {"改", "修改"}:
        return _ok(_edit(profile, arg or ""))
    if action in {"别学", "禁用"}:
        phrase = (arg or "").strip().strip("「」『』\"'")
        if not phrase:
            return _ok("要禁哪句？例如：表达 别学 人机")
        add_ban(profile, phrase)
        return _ok(f"记住了，不再使用「{phrase}」。")
    if action in {"开关", "暂停", "恢复"}:
        profile["inject_enabled"] = not profile.get("inject_enabled", True)
        touch(profile)
        state = "会" if profile["inject_enabled"] else "不会"
        return _ok(f"好，之后回复{state}再带这些表达参考。学习记录还在。")
    if action in {"称呼", "标题"}:
        title = (arg or "").strip()
        if not title:
            return _ok("要写成：表达 称呼 十六")
        profile["title"] = title[:24]
        touch(profile)
        return _ok(f"档案标题改成「{profile['title']}」了。")
    if action in {"标签", "tags"}:
        tags = [item.strip() for item in arg.replace("，", " ").replace(",", " ").split() if item.strip()]
        if not tags:
            return _ok("例如：表达 标签 温柔 可爱")
        profile["style_tags"] = tags[:4]
        touch(profile)
        return _ok("标签更新了：" + "，".join(profile["style_tags"]))
    if action in {"档位", "gear"}:
        gear = (arg or "").strip()
        if gear not in {"affectionate", "plain", "neutral"}:
            return _ok("档位只能是 affectionate、plain 或 neutral。")
        profile["gear"] = gear
        profile["gear_locked"] = True
        touch(profile)
        return _ok(f"表达档位固定成 {gear}。")
    if action in {"导入", "import"}:
        if arg and looks_like_archive(arg):
            return _ok(import_text(profile, arg))
        profile["import_buffer"] = ""
        touch(profile)
        return _ok("下一条开始把旧档案贴过来。贴完发「表达 导入完成」。不想导了就发「表达 导入取消」。")
    if action in {"导入完成", "完成导入"}:
        buffer = profile.get("import_buffer") or ""
        if not str(buffer).strip():
            return _ok("还没收到档案正文。")
        return _ok(import_text(profile, buffer))
    if action in {"导入取消", "取消导入"}:
        profile["import_buffer"] = None
        touch(profile)
        return _ok("导入取消了。")
    if action in {"导出", "export"}:
        return {"reply": "导出文件来了。", "parts": ["导出文件来了。"], "save": False, "export": True}
    if action in {"清空", "reset"}:
        return _ok("这会删掉你这份表达档案。真要删，再发一次：表达 确认清空")
    if action in {"确认清空"}:
        fresh = new_profile(profile.get("user_id", ""), profile.get("user_name", ""))
        fresh["title"] = profile.get("title") or ""
        profile.clear()
        profile.update(fresh)
        return _ok("清掉了。之后只从新的对话里学。")
    if action in {"学习", "learn"}:
        return {"reply": "", "parts": [], "save": False, "learn": True}
    return _ok("没听懂这个子命令。说「表达 帮助」看一遍。")


def absorb_import_piece(profile: dict, text: str) -> str | None:
    """While an import is open, fold the next message in. Return a reply or None."""
    if profile.get("import_buffer") is None:
        return None
    piece = text or ""
    if looks_like_archive(piece) and "【七、" in piece:
        return import_text(profile, (profile.get("import_buffer") or "") + "\n" + piece)
    profile["import_buffer"] = ((profile.get("import_buffer") or "") + "\n" + piece).strip()
    if len(profile["import_buffer"]) > 200_000:
        profile["import_buffer"] = None
        return "这份太长了，导入停掉了。分成更小的文本再试。"
    if looks_like_archive(profile["import_buffer"]) and "【七、" in profile["import_buffer"]:
        return import_text(profile, profile["import_buffer"])
    return f"先攒着，目前 {len(profile['import_buffer'])} 字。贴完发「表达 导入完成」。"


def _set_many(profile: dict, arg: str, source: str, target: str, verb: str) -> str:
    tokens = parse_tokens(arg)
    if not tokens:
        return f"要写序号。例如：表达 {verb} 1"
    pool = rules_by_state(profile, source)
    if tokens == ["*"]:
        chosen = list(pool)
    else:
        chosen = []
        for token in tokens:
            found = find_rule(profile, token, state=source)
            if found and found not in chosen:
                chosen.append(found)
    if not chosen:
        return "没找到对应的说法。先看「表达 待审」。"
    for rule in chosen:
        set_state(profile, rule, target)
    return f"已经{verb} {len(chosen)} 条。"


def _edit(profile: dict, arg: str) -> str:
    token, _, rest = (arg or "").partition(" ")
    rest = rest.strip()
    if not token or not rest:
        return "要写成：表达 改 1 先接话头，别写长解释"
    rule = find_rule(profile, token) or find_rule(profile, token, state="pending")
    if rule is None or rule.get("state") == "rejected":
        pending = find_rule(profile, token, state="pending")
        approved = find_rule(profile, token, state="approved")
        rule = pending or approved
    if rule is None:
        return "没找到这条。"
    rule["instruction"] = rest[:800]
    touch(profile)
    return "用法改好了。"


def _list_rules(rules: list[dict], empty: str) -> str:
    if not rules:
        return empty
    lines = []
    for index, rule in enumerate(rules[:20], 1):
        pattern = rule.get("pattern") or "（没有固定说法）"
        lines.append(f"{index}. {pattern}\n   {rule.get('situation') or ''}")
    if len(rules) > 20:
        lines.append(f"……还有 {len(rules) - 20} 条，序号照旧能用。")
    return "\n".join(lines)


def _ok(text: str) -> dict:
    return {"reply": text, "parts": split_text(text), "save": True}


def export_json(profile: dict) -> str:
    return json.dumps(profile, ensure_ascii=False, indent=2)


def should_keep_sample(text: str) -> bool:
    raw = (text or "").strip()
    if len(raw) < 1 or len(raw) > 400:
        return False
    if raw.startswith("/") or raw.startswith("表达"):
        return False
    if raw in {"[图片]", "[表情]", "[语音]", "[视频]", "[文件]"}:
        return False
    return True


def remember_sample(profile: dict, text: str, *, max_samples: int, max_chars: int) -> bool:
    if not should_keep_sample(text):
        return False
    return add_sample(profile, text, max_samples=max_samples, max_chars=max_chars)
