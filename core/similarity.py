"""Pattern dedup. Placeholders collapse so templates can merge."""

from __future__ import annotations

import re
import unicodedata

_PLACEHOLDER = re.compile(
    r"\[.+?\]|\{.+?\}|【.+?】|<.+?>|_{2,}|X{1,3}|x{1,3}|……+|…+|\.{2,}"
)
_GAP = re.compile(r"[^\w\u3400-\u9fff]+", re.UNICODE)
_SLOT = "□"


def _norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text or "").casefold().strip()


def pattern_key(pattern: str) -> str:
    text = _PLACEHOLDER.sub(_SLOT, _norm(pattern))
    text = _GAP.sub("", text)
    text = re.sub(r"□+", _SLOT, text)
    return text


def _bigrams(text: str) -> frozenset[str]:
    if len(text) < 2:
        return frozenset()
    return frozenset(text[i:i + 2] for i in range(len(text) - 1))


def similarity(left: str, right: str) -> float:
    a = pattern_key(left).replace(_SLOT, "")
    b = pattern_key(right).replace(_SLOT, "")
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ga, gb = _bigrams(a), _bigrams(b)
    if not ga or not gb:
        return 0.0
    union = len(ga | gb)
    return (len(ga & gb) / union) if union else 0.0


def same_pattern(left: str, right: str, threshold: float = 0.82) -> bool:
    if pattern_key(left) and pattern_key(left) == pattern_key(right):
        return True
    return similarity(left, right) >= threshold
