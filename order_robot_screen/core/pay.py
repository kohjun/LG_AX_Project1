"""가상 결제 창구. 진짜 돈은 오가지 않고, 카드 번호 같은 결제 정보는 받는 칸이 아예 없다.

request(금액, 방법)은 승인, 거절, 시간 초과 가운데 하나를 돌려준다.
실제 결제 단말을 붙일 때는 같은 모양의 request()를 가진 것으로 바꿔 끼운다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from core.money import is_amount

APPROVED, DECLINED, TIMEOUT = "승인", "거절", "시간 초과"
RESULTS = (APPROVED, DECLINED, TIMEOUT)

METHODS = {
    "card": {"ko": "카드", "en": "Card"},
    "mobile": {"ko": "휴대폰 결제", "en": "Mobile pay"},
}


class PayError(Exception):
    """결제 창구를 잘못 불렀거나 창구가 엉뚱한 답을 했다. 손님 탓인 '거절'과는 다르다."""


@dataclass(frozen=True)
class PayResult:
    status: str  # 승인, 거절, 시간 초과
    amount: int
    method: str
    approval_no: str | None = None  # 승인일 때만
    reason: str = ""

    @property
    def ok(self) -> bool:
        return self.status == APPROVED


class VirtualPay:
    """정해 준 대본대로 답하는 결제 창구.

    VirtualPay()                      언제나 승인
    VirtualPay([DECLINED, TIMEOUT])   첫 번째는 거절, 두 번째는 시간 초과, 그 뒤로는 승인
    """

    def __init__(self, script: Iterable[str] = (), default: str = APPROVED):
        self._script = list(script)
        self._default = default
        for status in (*self._script, default):
            if status not in RESULTS:
                raise PayError(f"모르는 결과: {status!r}")
        self.requests: list[PayResult] = []  # 지금까지 받은 요청과 그 답

    def plan(self, *statuses: str, then: str | None = None) -> None:
        """다음 요청들에 이렇게 답하게 한다. then은 그 뒤로 계속할 답. 화면에서 거절과 시간 초과를 일부러 내 볼 때 쓴다."""
        for status in (*statuses, *([then] if then is not None else [])):
            if status not in RESULTS:
                raise PayError(f"모르는 결과: {status!r}")
        self._script = list(statuses)
        if then is not None:
            self._default = then

    def request(self, amount: int, method: str) -> PayResult:
        if not is_amount(amount) or amount == 0:
            raise PayError(f"결제 금액 {amount!r}은 1원 이상의 정수여야 함")
        if method not in METHODS:
            raise PayError(f"모르는 결제 방법: {method!r}")

        status = self._script.pop(0) if self._script else self._default
        if status == APPROVED:
            number = sum(r.ok for r in self.requests) + 1
            result = PayResult(APPROVED, amount, method, approval_no=f"V{number:06d}")
        elif status == DECLINED:
            result = PayResult(DECLINED, amount, method, reason="가상 결제 창구가 거절함")
        else:
            result = PayResult(TIMEOUT, amount, method, reason="가상 결제 창구가 답하지 않음")
        self.requests.append(result)
        return result
