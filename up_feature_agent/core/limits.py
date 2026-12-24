"""가전이 받아 주는 값의 한계. 검사기와 가상 가전이 같은 표를 본다."""

from __future__ import annotations

from typing import NamedTuple


class Blocked(Exception):
    """기능이 정해진 한계를 넘으려고 했다."""


class Limit(NamedTuple):
    label: str
    low: float
    high: float
    whole: bool = True  # 정수만 받는가

    def check(self, value: object) -> None:
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        if not number or not self.low <= value <= self.high:
            raise Blocked(f"{self.label} {value!r}: {self.low}~{self.high}만 됨")
        if self.whole and value != int(value):
            raise Blocked(f"{self.label} {value!r}: 정수만 됨")
