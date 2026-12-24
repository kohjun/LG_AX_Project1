"""글자가 차지하는 자리를 계산한다. 브라우저 없이 넘침을 미리 알아보려는 것이다.

폭은 Noto Sans KR을 크롬에서 잰 값이다(글꼴 크기 1000 기준, 2026-12-23).
그리는 쪽(draw.py)이 글자 사이를 좁히는 조정(커닝)과 이음자를 꺼 두어서, 글의 폭은 글자 폭을 더한 값과 같다.
다른 글꼴로 그리면 어긋난다. BUILD 02부터는 브라우저에서 직접 잰다.
"""

from __future__ import annotations

import json
import math
from functools import lru_cache
from pathlib import Path

CRITERIA = Path(__file__).with_name("criteria.json")

# 글자 ' '(32)부터 '~'(126)까지의 폭. 보통 굵기와 굵은 굵기
_ASCII = (
    280,323,475,555,555,921,680,279,338,338,467,555,279,348,279,393,555,555,555,555,555,555,555,555,555,555,279,279,555,
    555,555,475,946,608,657,638,688,589,552,689,728,293,535,646,543,812,723,742,633,742,635,596,599,721,575,878,573,531,
    603,338,392,338,555,559,606,563,618,510,620,554,325,564,607,275,275,552,284,926,610,606,620,620,388,468,377,607,521,
    802,498,521,475,338,270,338,556,
)
_ASCII_BOLD = (
    280,372,577,590,590,963,740,326,378,378,507,590,326,371,326,390,590,590,590,590,590,590,590,590,590,590,326,326,590,
    590,590,515,1007,641,681,656,714,615,585,717,757,330,568,686,578,853,749,770,667,770,682,624,625,748,619,915,627,580,
    613,378,387,378,590,567,626,591,644,527,644,581,372,597,640,304,306,604,315,964,641,626,644,644,437,495,421,637,576,
    863,562,574,511,378,296,378,592,
)
_OTHER = {"₩": (555, 590), "·": (279, 326), "×": (1000, 1000), "−": (555, 590), "…": (1000, 1000)}
_HANGUL = 920  # 한글 한 글자
_UNKNOWN = 1000  # 재 보지 않은 글자는 넉넉하게


@lru_cache
def criteria() -> dict:
    return json.loads(CRITERIA.read_text(encoding="utf-8"))


def px_per_mm(rules: dict | None = None) -> float:
    screen = (rules or criteria())["screen"]
    return math.hypot(screen["width_px"], screen["height_px"]) / (screen["diagonal_inch"] * 25.4)


def font_px(scale: float = 1.0, rules: dict | None = None) -> int:
    """글자 높이가 기준표의 최저 높이 x 배율이 되는 글꼴 크기."""
    rules = rules or criteria()
    height_px = rules["criteria"]["C1"]["min_mm"] * px_per_mm(rules)
    return math.ceil(height_px / rules["font"]["glyph_ratio"] * scale)


def glyph_mm(size_px: float, rules: dict | None = None) -> float:
    """그 글꼴 크기로 그린 글자의 높이(mm)."""
    rules = rules or criteria()
    return size_px * rules["font"]["glyph_ratio"] / px_per_mm(rules)


def char_units(ch: str, bold: bool = False) -> int:
    code = ord(ch)
    if 32 <= code <= 126:
        return (_ASCII_BOLD if bold else _ASCII)[code - 32]
    if ch in _OTHER:
        return _OTHER[ch][bold]
    if 0xAC00 <= code <= 0xD7A3 or 0x3131 <= code <= 0x318E:
        return _HANGUL
    return _UNKNOWN


def text_width(text: str, size_px: float, bold: bool = False) -> float:
    return sum(char_units(ch, bold) for ch in text) * size_px / 1000


def wrap(text: str, size_px: float, width: float, bold: bool = False) -> list[str]:
    """그 폭에서 줄이 어떻게 나뉘는지. 낱말 사이에서만 나누고, 한 줄보다 긴 낱말은 글자에서 나눈다."""
    lines: list[str] = []
    for paragraph in str(text).split("\n"):
        line = ""
        for word in paragraph.split(" "):
            candidate = f"{line} {word}" if line else word
            if text_width(candidate, size_px, bold) <= width:
                line = candidate
                continue
            if line:
                lines.append(line)
            line = word
            while text_width(line, size_px, bold) > width and len(line) > 1:
                cut = len(line) - 1
                while cut > 1 and text_width(line[:cut], size_px, bold) > width:
                    cut -= 1
                lines.append(line[:cut])
                line = line[cut:]
        lines.append(line)
    return lines


def text_need(text: str, size_px: float, line_px: float, width: float, bold: bool = False) -> tuple[float, float]:
    """그 폭의 칸에 넣을 때 필요한 폭과 높이."""
    lines = wrap(text, size_px, max(width, 1), bold)
    return max(text_width(line, size_px, bold) for line in lines), len(lines) * line_px
