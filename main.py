"""AstrBot plugin: learn how one person speaks, then borrow it lightly.

Only expression learning, review and correction. No schedule, diary or
proactive life simulation.
"""

import asyncio
import time
from datetime import datetime
from pathlib import Path

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

from .core.burst import BurstBuffer
from .core.commands import parse_command
from .core.correct import apply_feedback, apply_forbid, feedback_kind
from .core.fingerprint import classify_message
from .core.inject import mark_used, render_injection, select_rules, select_scene_rule
from .core.learn import apply_learning, build_prompt, extract_json, limit_for
from .core.ops import (
    absorb_import_piece,
    export_json,
    handle_command,
    import_text,
    looks_like_archive,
    remember_sample,
)
from .core.profile import TZ, sample_texts
from .core.store import Store

PLUGIN_NAME = "astrbot_plugin_expression_learn"
ROOT = Path(__file__).resolve().parent

try:
    from astrbot.api.star import StarTools
except Exception:  # pragma: no cover - older AstrBot
    StarTools = None


@register(
    "astrbot_plugin_expression_learn",
    "shimokin1208",
    "记住一个人怎么说话。说法先待审，通过之后才用进回复。",
    "1.3.2",
)
class ExpressionLearn(Star):
    def __init__(self, context: Context, config=None):
        super().__init__(context)
        self.config = config or {}
        self.store = Store(self._data_dir())
        self.locks: dict[str, asyncio.Lock] = {}
        self.running: set[str] = set()
        self.bursts = BurstBuffer()
        self._register_web()
