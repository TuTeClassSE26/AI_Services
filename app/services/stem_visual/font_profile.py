"""Pinned, self-contained Latin Modern font for the black-and-white SVG profile."""

import base64
import hashlib
from pathlib import Path

FONT_HASH = "1aa18cfefa58132c52ce5de70db1fd1154201c19cd2b2cdaffba4906a33e6852"
FONT_FAMILY = "LMStem"


def embedded_font_css() -> str:
    """Load only the licensed bundled font, checking its pinned digest."""
    data = (Path(__file__).parent / "assets" / "lmroman10-regular.otf").read_bytes()
    if hashlib.sha256(data).hexdigest() != FONT_HASH:
        raise ValueError("Pinned font missing or corrupt")
    encoded = base64.b64encode(data).decode("ascii")
    return f"@font-face{{font-family:{FONT_FAMILY};src:url(data:font/otf;base64,{encoded}) format('opentype');}}"
