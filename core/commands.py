"""Chat commands. Pure parsing, no AstrBot types."""

from __future__ import annotations

import re

_PREFIXES = ("/表达学习", "/表达", "表达学习", "表达", "/el", "el")


def parse_command(text: str) -> tuple[str, str] | None:
    raw = (text or "").strip()
    if not raw:
        return None
    for prefix in _PREFIXES:
        if raw == prefix:
            return ("summary", "")
        if raw.startswith(prefix + " ") or raw.startswith(prefix + "\n"):
            rest = raw[len(prefix):].strip()
            # Long paste after 导入 stays one argument.
            head, _, arg = rest.partition(" ")
            head = head.strip()
            if head in {"导入"} and "\n" in rest:
                return ("import", rest.split("\n", 1)[1].strip() or arg)
            return (head, arg.strip())
    return None


def parse_tokens(arg: str) -> list[str]:
    arg = (arg or "").strip()
    if not arg:
        return []
    if arg in {"全部", "所有", "all"}:
        return ["*"]
    found = re.findall(r"[0-9A-Za-z]{1,12}", arg)
    return found or [arg]


HELP = """表达学习，只学你怎么说话，不管日程和人设。
表达            看摘要
表达 档案       导出这份学习档案（会分段）
表达 场景       看闲聊/提问/请求/短确认的习惯
表达 通过场景   启用这些场景习惯
表达 待审       看还没采纳的说法
表达 通过 1     采纳待审序号，也可以「通过 全部」
表达 拒绝 1     丢掉这条，以后不学同样的
表达 停用 1     已采纳的先停掉
表达 改 1 用法  改这条怎么用
表达 学习       用最近的原话立刻学一轮
表达 别学 某个词  这个说法不要再出现
表达 开关       暂停或恢复往回复里塞参考
表达 等待 6     连续消息静默这么多秒再一起回
表达 称呼 名字  档案标题
表达 标签 温柔 可爱
表达 档位 affectionate
表达 导入       下一条起粘贴旧档案，发完再说「表达 导入完成」
表达 导入取消
表达 导出       发 JSON
表达 清空       再发一次「表达 确认清空」才真删

直接说「不要说『某个词』」会马上记住。
刚注入过的说法，你回「别这么说 / 太人机了」或「这个语气可以」，会计入纠正。"""
