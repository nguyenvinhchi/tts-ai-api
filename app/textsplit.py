"""Split text into sentences for streaming. Each sentence is generated and sent as one piece."""

from __future__ import annotations

import re

# Break after . ! ? … when followed by whitespace, and at line breaks.
_BREAK = re.compile(r"(?<=[.!?…])\s+|\n+")


def split_sentences(text: str) -> list[str]:
    """Return the non-empty sentences of text, in order. Always returns at least one item for non-blank text.

    Simple rule: no abbreviation handling, so "Dr. Lee" splits after "Dr.".
    """
    parts = [p.strip() for p in _BREAK.split(text)]
    parts = [p for p in parts if p]
    return parts or [text.strip()]
