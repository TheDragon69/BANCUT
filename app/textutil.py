"""Small language helpers shared by the planner and captions."""

from __future__ import annotations

import re

_EDGE_PUNCT = re.compile(r"^[^\w]+|[^\w]+$")
_PUNCT_SPACE = re.compile(r" (?=[,.!?;:…)\]])|(?<=[(\[]) ")


def strip_punct(token: str) -> str:
    return _EDGE_PUNCT.sub("", token or "").strip("_")


def tidy_caption(text: str) -> str:
    return _PUNCT_SPACE.sub("", " ".join(text.split()))
