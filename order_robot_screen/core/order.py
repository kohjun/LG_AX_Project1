"""주문 상태. 한 테이블의 담기, 빼기, 고치기, 합계, 결제를 맡는다.

지키는 것
- 금액을 밖에서 받지 않는다. 가격은 메뉴판에서 읽고, 합계는 total()만 계산하고,
  결제 금액은 pay()가 스스로 정한다.
- 결제로 넘어가려면 손님이 화면에서 주문 내역을 눌러 확인해야 한다. 말만으로는 안 된다.
- 확인한 뒤에 무엇이든 바뀌면(담은 것, 선택, 메뉴판의 가격, 품절) 확인은 없던 일이 된다.
- 결제 중에는 주문을 고칠 수 없고, 금액은 확인한 그대로 굳는다.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Mapping

from core.menu import MANY, ONE, Menu, MenuError, MenuItem
from core.money import split_evenly
from core.pay import APPROVED, METHODS, RESULTS, PayError, PayResult

ORDERING, PAYING, PAID, CANCELLED = "주문 중", "결제 중", "결제 끝", "취소"
STATES = (ORDERING, PAYING, PAID, CANCELLED)

TOUCH, VOICE = "touch", "voice"  # 손님의 뜻이 들어온 길

MAX_QTY = 20  # 한 줄에 담을 수 있는 개수. 잘못 알아들은 "백 개"를 막는 값이며 가정이다
MAX_PARTS = 10  # 나눠 낼 수 있는 사람 수. 가정이다


class OrderError(Exception):
    """주문을 그렇게 바꿀 수 없다. code는 까닭의 종류, 글은 사람에게 보여 줄 까닭이다."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Line:
    """주문 내역의 한 줄. 가격은 들어 있지 않다. 가격은 Order에게 묻는다."""

    line_id: int
    menu_id: str
    qty: int
    options: Mapping[str, object]  # {선택 사항 번호: 고른 것}. 여러 개 고르는 것은 튜플. 읽기만 됨


@dataclass(frozen=True)
class Payment:
    """결제를 한 번 시도한 기록. 거절과 시간 초과도 남긴다."""

    share: int  # 몇 번째 몫인가(0부터)
    amount: int
    method: str
    status: str
    approval_no: str | None = None


class Order:
    def __init__(self, menu: Menu, table: int):
        self.menu = menu
        self.table = table
        self.id: int | None = None  # 데이터베이스에 적을 때 받는 번호
        self.status = ORDERING
        self._lines: list[Line] = []
        self._next_line = 1
        self._confirmed: tuple | None = None
        self._frozen: dict[int, int] = {}  # 결제로 넘어갈 때 굳힌 한 개 값
        self._shares: tuple[int, ...] = ()  # 결제 중일 때 나눈 몫
        self._payments: list[Payment] = []

    # 보기

    @property
    def lines(self) -> tuple[Line, ...]:
        return tuple(self._lines)

    @property
    def shares(self) -> tuple[int, ...]:
        """결제 중일 때 한 사람씩 낼 몫."""
        return self._shares

    @property
    def payments(self) -> tuple[Payment, ...]:
        """결제를 시도한 기록. 거절과 시간 초과도 들어 있다."""
        return tuple(self._payments)

    def line(self, line_id: int) -> Line:
        for line in self._lines:
            if line.line_id == line_id:
                return line
        raise OrderError("no_line", f"주문 내역에 없는 줄: {line_id!r}")

    def find_lines(self, menu_id: str) -> list[Line]:
        return [line for line in self._lines if line.menu_id == menu_id]

    def unit_price(self, line: Line) -> int:
        """한 개 값 = 메뉴판의 가격 + 고른 선택 사항의 값."""
        if line.line_id in self._frozen:
            return self._frozen[line.line_id]
        item = self.menu.get(line.menu_id)
        return item.price + sum(choice.extra for choice in self._choices(item, line.options))

    def line_total(self, line: Line) -> int:
        return self.unit_price(line) * line.qty

    def total(self) -> int:
        """합계. 금액을 더하는 곳은 여기 하나뿐이다."""
        return sum(self.line_total(line) for line in self._lines)

    def count(self) -> int:
        return sum(line.qty for line in self._lines)

    def line_allergens(self, line: Line) -> list[str]:
        """메뉴의 알레르기에 고른 선택 사항의 알레르기를 더한 것. 메뉴판의 목록 순서."""
        item = self.menu.get(line.menu_id)
        names = set(item.allergens)
        for choice in self._choices(item, line.options):
            names.update(choice.allergens)
        return [name for name in self.menu.allergens if name in names]

    def option_text(self, line: Line, lang: str = "ko") -> list[str]:
        """기본값이 아닌 선택만 글로. 예: ['덜 맵게', '공깃밥']"""
        item = self.menu.get(line.menu_id)
        words = []
        for group_id in item.options:
            group = self.menu.group(group_id)
            picked = line.options[group_id]
            if group.kind == ONE:
                if picked != group.default:
                    words.append(group.choice(picked).name(lang))
            else:
                words.extend(group.choice(choice_id).name(lang) for choice_id in picked)
        return words

    def _choices(self, item: MenuItem, options: Mapping[str, object]):
        for group_id in item.options:
            group = self.menu.group(group_id)
            picked = options[group_id]
            for choice_id in (picked,) if group.kind == ONE else picked:
                yield group.choice(choice_id)

    # 담기, 빼기, 고치기

    def add_item(self, menu_id: str, qty: int = 1, options: Mapping[str, object] | None = None) -> Line:
        """담는다. 메뉴와 선택이 같은 줄이 이미 있으면 그 줄의 개수를 늘린다."""
        self._must_be_ordering()
        item = self._item(menu_id)
        if item.sold_out:
            raise OrderError("sold_out", f"품절: {item.name_ko}")
        self._check_qty(qty)
        picked = self._normalize(item, options)

        same = self._same_line(menu_id, picked)
        if same is not None:
            self._check_qty(same.qty + qty)
            return self._replace(same, qty=same.qty + qty)
        line = Line(self._next_line, menu_id, qty, picked)
        self._next_line += 1
        self._lines.append(line)
        self._changed()
        return line

    def remove_item(self, line_id: int, qty: int | None = None) -> int:
        """뺀다. qty를 주지 않으면 줄을 통째로 뺀다. 실제로 뺀 개수를 돌려준다."""
        self._must_be_ordering()
        line = self.line(line_id)
        if qty is None or (self._is_count(qty) and qty >= line.qty):
            self._lines.remove(line)
            self._changed()
            return line.qty
        if not self._is_count(qty):
            raise OrderError("bad_qty", f"뺄 개수 {qty!r}은 1 이상의 정수여야 함")
        self._replace(line, qty=line.qty - qty)
        return qty

    def set_qty(self, line_id: int, qty: int) -> Line:
        self._must_be_ordering()
        line = self.line(line_id)
        self._check_qty(qty)
        return self._replace(line, qty=qty)

    def set_option(self, line_id: int, group_id: str, choice: object) -> Line:
        """선택 사항 하나를 바꾼다. 바꾼 결과가 다른 줄과 같아지면 두 줄을 합친다."""
        self._must_be_ordering()
        line = self.line(line_id)
        item = self._item(line.menu_id)
        picked = self._normalize(item, {**line.options, group_id: choice})

        same = self._same_line(line.menu_id, picked)
        if same is not None and same is not line:
            self._check_qty(same.qty + line.qty)
            self._lines.remove(line)
            return self._replace(same, qty=same.qty + line.qty)
        return self._replace(line, options=picked)

    def clear(self) -> None:
        self._must_be_ordering()
        self._lines.clear()
        self._changed()

    # 확인과 결제

    @property
    def confirmed(self) -> bool:
        """손님이 눌러 확인한 내역이 지금 내역과 똑같은가."""
        return self._confirmed is not None and self._confirmed == self._snapshot()

    def confirm(self, by: str) -> int:
        """결제 전에 주문 내역을 확인받는다. 터치(TOUCH)로만 된다. 확인한 합계를 돌려준다."""
        self._must_be_ordering()
        if by != TOUCH:
            raise OrderError("need_touch", "결제로 넘어가는 확인은 화면을 눌러서만 됨")
        if not self._lines:
            raise OrderError("empty", "담은 것이 없음")
        gone = [self.menu.get(line.menu_id).name_ko for line in self._lines if self.menu.get(line.menu_id).sold_out]
        if gone:
            raise OrderError("sold_out", f"품절이 된 메뉴가 있음: {', '.join(gone)}")
        self._confirmed = self._snapshot()
        return self.total()

    def start_pay(self, parts: int = 1) -> list[int]:
        """결제로 넘어간다. parts명이 똑같이 나눠 낸다. 한 사람씩 낼 몫을 돌려준다."""
        self._must_be_ordering()
        if not self.confirmed:
            raise OrderError("need_confirm", "주문 내역을 화면에서 확인받은 뒤에만 결제로 넘어감")
        total = self.total()
        if total == 0:
            raise OrderError("nothing_to_pay", "낼 돈이 없음")
        if not self._is_count(parts) or parts > MAX_PARTS or parts > total:
            raise OrderError("bad_parts", f"나눠 내는 사람 수 {parts!r}은 1~{MAX_PARTS}")
        self._frozen = {line.line_id: self.unit_price(line) for line in self._lines}
        self._shares = tuple(split_evenly(total, parts))
        self.status = PAYING
        return list(self._shares)

    def pay(self, gateway, method: str, share: int | None = None) -> PayResult:
        """몫 하나를 결제한다. 금액은 받지 않고 스스로 정한다.

        거절이나 시간 초과면 결제 중에 그대로 머문다. 주문 내역은 바뀌지 않는다.
        모든 몫이 승인되면 결제 끝이 된다.
        """
        if self.status != PAYING:
            raise OrderError("not_paying", f"결제 중이 아님(지금은 {self.status})")
        if method not in METHODS:
            raise OrderError("bad_method", f"모르는 결제 방법: {method!r}")
        unpaid = self.unpaid_shares()
        if share is None:
            share = unpaid[0]
        elif not isinstance(share, int) or isinstance(share, bool) or not 0 <= share < len(self.shares):
            raise OrderError("bad_share", f"없는 몫: {share!r}")
        elif share not in unpaid:
            raise OrderError("already_paid", f"{share + 1}번째 몫은 이미 결제됨")

        amount = self.shares[share]
        result = gateway.request(amount, method)
        if (
            not isinstance(result, PayResult)
            or result.status not in RESULTS
            or result.amount != amount
            or result.method != method
        ):
            raise PayError(f"결제 창구의 답이 요청과 다름: {result!r}")

        self._payments.append(Payment(share, amount, method, result.status, result.approval_no))
        if not self.unpaid_shares():
            self.status = PAID
        return result

    def resplit(self, parts: int) -> list[int]:
        """결제 중에 나눠 내는 사람 수를 바꾼다. 아직 아무도 내지 않았을 때만 된다. 금액은 굳은 그대로다."""
        if self.status != PAYING:
            raise OrderError("not_paying", f"결제 중이 아님(지금은 {self.status})")
        if self.paid():
            raise OrderError("already_paid", "이미 결제된 몫이 있어 나누는 사람 수를 바꿀 수 없음")
        total = self.total()
        if not self._is_count(parts) or parts > MAX_PARTS or parts > total:
            raise OrderError("bad_parts", f"나눠 내는 사람 수 {parts!r}은 1~{MAX_PARTS}")
        self._shares = tuple(split_evenly(total, parts))
        return list(self._shares)

    def back_to_order(self) -> None:
        """결제 중에서 주문 중으로 돌아간다. 이미 결제된 몫이 있으면 안 된다."""
        if self.status != PAYING:
            raise OrderError("not_paying", f"결제 중이 아님(지금은 {self.status})")
        if self.paid():
            raise OrderError("already_paid", "이미 결제된 금액이 있어 직원이 필요함")
        self.status = ORDERING
        self._shares = ()
        self._frozen = {}
        self._confirmed = None

    def cancel(self) -> None:
        """주문을 취소한다. 이미 결제된 금액이 있으면 로봇이 되돌릴 수 없으므로 안 된다."""
        if self.status == CANCELLED:
            return
        if self.paid():
            raise OrderError("already_paid", "이미 결제된 금액이 있어 직원이 필요함")
        self.status = CANCELLED
        self._shares = ()
        self._confirmed = None

    def unpaid_shares(self) -> list[int]:
        done = {p.share for p in self.payments if p.status == APPROVED}
        return [i for i in range(len(self.shares)) if i not in done]

    def paid(self) -> int:
        return sum(p.amount for p in self.payments if p.status == APPROVED)

    def remaining(self) -> int:
        return self.total() - self.paid()

    # 내보내기와 점검

    def to_dict(self, lang: str = "ko") -> dict:
        """다른 부분(화면, AI, 채점)에 건네는 주문 상태. 여기 나온 값을 고쳐도 주문은 바뀌지 않는다."""
        return {
            "id": self.id,
            "table": self.table,
            "status": self.status,
            "lines": [
                {
                    "line_id": line.line_id,
                    "menu_id": line.menu_id,
                    "name": self.menu.get(line.menu_id).name(lang),
                    "qty": line.qty,
                    "options": {k: list(v) if isinstance(v, tuple) else v for k, v in line.options.items()},
                    "option_text": self.option_text(line, lang),
                    "unit_price": self.unit_price(line),
                    "line_total": self.line_total(line),
                    "allergens": self.line_allergens(line),
                }
                for line in self._lines
            ],
            "count": self.count(),
            "total": self.total(),
            "confirmed": self.confirmed,
            "shares": list(self.shares),
            "paid": self.paid(),
            "remaining": self.remaining(),
            "payments": [
                {"share": p.share, "amount": p.amount, "method": p.method, "status": p.status, "approval_no": p.approval_no}
                for p in self.payments
            ],
        }

    def audit(self) -> list[str]:
        """돈이 맞는지 스스로 점검한다. 문제가 없으면 빈 목록."""
        problems = []
        total = self.total()
        if self.status in (PAYING, PAID) and sum(self.shares) != total:
            problems.append(f"몫의 합 {sum(self.shares)}이 합계 {total}과 다름")
        if self.paid() > total:
            problems.append(f"결제된 금액 {self.paid()}이 합계 {total}보다 많음")
        if self.status == PAID and self.paid() != total:
            problems.append(f"결제 끝인데 결제된 금액 {self.paid()}이 합계 {total}과 다름")
        if self.status != PAID and self.shares and not self.unpaid_shares():
            problems.append("모든 몫이 결제됐는데 결제 끝이 아님")
        return problems

    # 안쪽

    def _must_be_ordering(self) -> None:
        if self.status != ORDERING:
            raise OrderError("locked", f"주문을 고칠 수 없음(지금은 {self.status})")

    def _item(self, menu_id: str) -> MenuItem:
        try:
            return self.menu.get(menu_id)
        except MenuError as error:
            raise OrderError("unknown_menu", str(error)) from None

    @staticmethod
    def _is_count(value: object) -> bool:
        return isinstance(value, int) and not isinstance(value, bool) and value >= 1

    def _check_qty(self, qty: object) -> None:
        if not self._is_count(qty) or qty > MAX_QTY:
            raise OrderError("bad_qty", f"개수 {qty!r}은 1~{MAX_QTY}의 정수여야 함")

    def _normalize(self, item: MenuItem, options: Mapping[str, object] | None) -> Mapping[str, object]:
        """선택 사항을 한 가지 모양으로 정리한다. 고르지 않은 것은 기본값으로 채운다."""
        given = dict(options or {})
        for group_id in given:
            if group_id not in item.options:
                raise OrderError("bad_option", f"{item.name_ko}에는 없는 선택 사항: {group_id!r}")
        picked: dict[str, object] = {}
        try:
            for group_id in item.options:
                group = self.menu.group(group_id)
                value = given.get(group_id)
                if group.kind == ONE:
                    choice_id = group.default if value is None else value
                    if not isinstance(choice_id, str):
                        raise MenuError(f"{group.name_ko}: 하나만 고름 {value!r}")
                    picked[group_id] = group.choice(choice_id).id
                else:
                    if value is None:
                        value = ()
                    elif isinstance(value, str):
                        value = (value,)
                    elif not isinstance(value, (list, tuple, set, frozenset)):
                        raise MenuError(f"{group.name_ko}: 고른 것은 목록으로 줌 {value!r}")
                    wanted = [group.choice(choice_id).id for choice_id in value]
                    picked[group_id] = tuple(c.id for c in group.choices if c.id in wanted)
        except MenuError as error:
            raise OrderError("bad_option", str(error)) from None
        return MappingProxyType(picked)

    def _same_line(self, menu_id: str, picked: Mapping[str, object]) -> Line | None:
        for line in self._lines:
            if line.menu_id == menu_id and line.options == picked:
                return line
        return None

    def _replace(self, line: Line, **changes) -> Line:
        new = replace(line, **changes)
        self._lines[self._lines.index(line)] = new
        self._changed()
        return new

    def _changed(self) -> None:
        self._confirmed = None

    def _snapshot(self) -> tuple:
        return tuple(
            (line.menu_id, line.qty, tuple(line.options.items()), self.unit_price(line), self.menu.get(line.menu_id).sold_out)
            for line in self._lines
        )
