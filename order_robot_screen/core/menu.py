"""메뉴판. 이름, 가격, 알레르기, 선택 사항이 나오는 곳은 여기 하나뿐이다.

화면도 주문도 금액을 따로 적어 두지 않고 그때그때 여기서 읽는다.
그래서 화면의 가격과 계산한 합계가 어긋날 수 없다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterable

from core.money import is_amount

SEED = Path(__file__).resolve().parent.parent / "data" / "menu.json"

ONE, MANY = "one", "many"  # 선택 사항의 종류: 하나만 고름, 여러 개 고름
MAX_SPICY = 3


class MenuError(Exception):
    """메뉴판에 없는 것을 찾았거나 메뉴판 자료가 잘못됐다."""


@dataclass(frozen=True)
class Choice:
    id: str
    name_ko: str
    name_en: str
    extra: int = 0  # 더 내는 돈
    allergens: tuple[str, ...] = ()

    def name(self, lang: str = "ko") -> str:
        return self.name_en if lang == "en" else self.name_ko


@dataclass(frozen=True)
class OptionGroup:
    id: str
    name_ko: str
    name_en: str
    kind: str  # ONE 또는 MANY
    choices: tuple[Choice, ...]
    default: str | None = None  # ONE일 때 고르지 않으면 들어가는 것

    def name(self, lang: str = "ko") -> str:
        return self.name_en if lang == "en" else self.name_ko

    def choice(self, choice_id: str) -> Choice:
        for choice in self.choices:
            if choice.id == choice_id:
                return choice
        raise MenuError(f"{self.name_ko}에 없는 선택: {choice_id!r}")


@dataclass(frozen=True)
class MenuItem:
    id: str
    name_ko: str
    name_en: str
    category: str
    price: int
    spicy: int = 0  # 0 안 매움 ~ 3 아주 매움
    allergens: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    options: tuple[str, ...] = ()  # 고를 수 있는 선택 사항의 번호
    desc_ko: str = ""
    desc_en: str = ""
    sold_out: bool = False

    def name(self, lang: str = "ko") -> str:
        return self.name_en if lang == "en" else self.name_ko

    def desc(self, lang: str = "ko") -> str:
        return self.desc_en if lang == "en" else self.desc_ko


class Menu:
    """메뉴판 한 장. 자료를 읽을 때 모두 검사하므로, 만들어졌다면 믿고 쓸 수 있다."""

    def __init__(self, data: dict):
        try:
            self._read(data)
        except (KeyError, TypeError, AttributeError) as error:
            raise MenuError(f"메뉴판 자료의 모양이 다름: {error!r}") from error

    @classmethod
    def from_file(cls, path: str | Path = SEED) -> "Menu":
        return cls(json.loads(Path(path).read_text(encoding="utf-8")))

    # 읽기

    def _read(self, data: dict) -> None:
        self.note: str = data.get("note", "")
        self.categories: dict[str, dict] = {c["id"]: dict(c) for c in data["categories"]}
        self.spicy_labels: list[dict] = [dict(s) for s in data["spicy_labels"]]
        self.allergens: dict[str, str] = {a["ko"]: a["en"] for a in data["allergens"]}
        self.tags: tuple[str, ...] = tuple(data.get("tags", ()))
        if len(self.spicy_labels) != MAX_SPICY + 1:
            raise MenuError(f"맵기 이름은 {MAX_SPICY + 1}개여야 함")

        self._groups: dict[str, OptionGroup] = {}
        for g in data["option_groups"]:
            choices = tuple(
                Choice(c["id"], c["ko"], c["en"], c.get("extra", 0), self._in_order(c.get("allergens", ()), g["id"]))
                for c in g["choices"]
            )
            group = OptionGroup(g["id"], g["ko"], g["en"], g["kind"], choices, g.get("default"))
            self._check_group(group)
            self._groups[group.id] = group

        self._items: dict[str, MenuItem] = {}
        for m in data["items"]:
            item = MenuItem(
                id=m["id"], name_ko=m["ko"], name_en=m["en"], category=m["category"], price=m["price"],
                spicy=m.get("spicy", 0), allergens=self._in_order(m.get("allergens", ()), m["id"]),
                tags=tuple(m.get("tags", ())),
                options=tuple(m.get("options", ())), desc_ko=m.get("desc_ko", ""), desc_en=m.get("desc_en", ""),
                sold_out=bool(m.get("sold_out", False)),
            )
            self._check_item(item)
            self._items[item.id] = item
        if not self._items:
            raise MenuError("메뉴가 하나도 없음")

    def _check_group(self, group: OptionGroup) -> None:
        where = f"선택 사항 {group.id}"
        if group.id in self._groups:
            raise MenuError(f"{where}: 번호가 겹침")
        if group.kind not in (ONE, MANY):
            raise MenuError(f"{where}: 종류는 {ONE!r} 아니면 {MANY!r}")
        ids = [c.id for c in group.choices]
        if not ids or len(ids) != len(set(ids)):
            raise MenuError(f"{where}: 고를 것이 없거나 겹침")
        for choice in group.choices:
            if not is_amount(choice.extra):
                raise MenuError(f"{where} {choice.id}: 더 내는 돈 {choice.extra!r}은 0 이상의 정수여야 함")
            self._check_allergens(choice.allergens, f"{where} {choice.id}")
        if group.kind == ONE and group.default not in ids:
            raise MenuError(f"{where}: 하나만 고르는 것은 기본값이 있어야 함")
        if group.kind == MANY and group.default is not None:
            raise MenuError(f"{where}: 여러 개 고르는 것은 기본값을 두지 않음")

    def _check_item(self, item: MenuItem) -> None:
        where = f"메뉴 {item.id}"
        if item.id in self._items:
            raise MenuError(f"{where}: 번호가 겹침")
        if not item.name_ko or not item.name_en:
            raise MenuError(f"{where}: 이름이 비었음")
        if item.category not in self.categories:
            raise MenuError(f"{where}: 없는 분류 {item.category!r}")
        if not is_amount(item.price):
            raise MenuError(f"{where}: 가격 {item.price!r}은 0 이상의 정수여야 함")
        if not is_amount(item.spicy) or item.spicy > MAX_SPICY:
            raise MenuError(f"{where}: 맵기 {item.spicy!r}는 0~{MAX_SPICY}")
        self._check_allergens(item.allergens, where)
        for tag in item.tags:
            if tag not in self.tags:
                raise MenuError(f"{where}: 없는 꼬리표 {tag!r}")
        if len(item.tags) != len(set(item.tags)):
            raise MenuError(f"{where}: 꼬리표가 겹침")
        if len(item.options) != len(set(item.options)):
            raise MenuError(f"{where}: 선택 사항이 겹침")
        for group_id in item.options:
            if group_id not in self._groups:
                raise MenuError(f"{where}: 없는 선택 사항 {group_id!r}")

    def _check_allergens(self, names: Iterable[str], where: str) -> None:
        for name in names:
            if name not in self.allergens:
                raise MenuError(f"{where}: 알레르기 이름 {name!r}은 목록에 없음")

    def _in_order(self, names: Iterable[str], where: str) -> tuple[str, ...]:
        """알레르기 이름을 목록의 순서로 맞춘다. 어느 화면에서나 같은 순서로 보이게 한다."""
        names = tuple(names)
        self._check_allergens(names, where)
        return tuple(name for name in self.allergens if name in names)

    # 찾기

    def __len__(self) -> int:
        return len(self._items)

    def __contains__(self, menu_id: object) -> bool:
        return menu_id in self._items

    def items(self) -> list[MenuItem]:
        """분류 순서대로, 같은 분류 안에서는 번호 순서대로."""
        order = {category: i for i, category in enumerate(self.categories)}
        return sorted(self._items.values(), key=lambda m: (order[m.category], m.id))

    def groups(self) -> list[OptionGroup]:
        return list(self._groups.values())

    def get(self, menu_id: str) -> MenuItem:
        try:
            return self._items[menu_id]
        except (KeyError, TypeError):
            raise MenuError(f"메뉴판에 없는 번호: {menu_id!r}") from None

    def group(self, group_id: str) -> OptionGroup:
        try:
            return self._groups[group_id]
        except (KeyError, TypeError):
            raise MenuError(f"없는 선택 사항: {group_id!r}") from None

    def find(
        self,
        *,
        text: str | None = None,
        category: str | None = None,
        max_spicy: int | None = None,
        min_spicy: int | None = None,
        without: Iterable[str] = (),
        max_price: int | None = None,
        tags: Iterable[str] = (),
        include_sold_out: bool = False,
    ) -> list[MenuItem]:
        """조건에 모두 맞는 메뉴. 모르는 조건은 조용히 넘기지 않고 틀렸다고 알린다.

        without은 들어 있으면 안 되는 알레르기 이름이다. 목록에 없는 이름("계란" 등)을
        그냥 넘기면 빼 달라는 것을 빼지 않은 채 답하게 되므로 MenuError를 낸다.
        선택 사항(치즈 등)으로 더해지는 알레르기는 여기서 보지 않는다.
        """
        without = tuple(without)
        tags = tuple(tags)
        self._check_allergens(without, "찾는 조건")
        for tag in tags:
            if tag not in self.tags:
                raise MenuError(f"찾는 조건: 없는 꼬리표 {tag!r}")
        if category is not None and category not in self.categories:
            raise MenuError(f"찾는 조건: 없는 분류 {category!r}")
        needle = text.replace(" ", "").lower() if text else ""

        found = []
        for item in self.items():
            if item.sold_out and not include_sold_out:
                continue
            if category is not None and item.category != category:
                continue
            if max_spicy is not None and item.spicy > max_spicy:
                continue
            if min_spicy is not None and item.spicy < min_spicy:
                continue
            if max_price is not None and item.price > max_price:
                continue
            if any(name in item.allergens for name in without):
                continue
            if any(tag not in item.tags for tag in tags):
                continue
            names = (item.name_ko + " " + item.name_en).replace(" ", "").lower()
            if needle and needle not in names:
                continue
            found.append(item)
        return found

    # 고치기. 가게 주인의 화면과 시험에서만 쓴다.

    def set_price(self, menu_id: str, price: int) -> None:
        if not is_amount(price):
            raise MenuError(f"가격 {price!r}은 0 이상의 정수여야 함")
        self._items[menu_id] = replace(self.get(menu_id), price=price)

    def set_sold_out(self, menu_id: str, sold_out: bool = True) -> None:
        self._items[menu_id] = replace(self.get(menu_id), sold_out=bool(sold_out))

    # 내보내기

    def to_dict(self) -> dict:
        """읽은 자료와 같은 모양으로 돌려준다. Menu(menu.to_dict())는 같은 메뉴판이다."""
        return {
            "note": self.note,
            "categories": [dict(c) for c in self.categories.values()],
            "spicy_labels": [dict(s) for s in self.spicy_labels],
            "allergens": [{"ko": ko, "en": en} for ko, en in self.allergens.items()],
            "tags": list(self.tags),
            "option_groups": [
                {
                    "id": g.id, "ko": g.name_ko, "en": g.name_en, "kind": g.kind,
                    **({"default": g.default} if g.default is not None else {}),
                    "choices": [
                        {"id": c.id, "ko": c.name_ko, "en": c.name_en, "extra": c.extra, "allergens": list(c.allergens)}
                        for c in g.choices
                    ],
                }
                for g in self._groups.values()
            ],
            "items": [
                {
                    "id": m.id, "ko": m.name_ko, "en": m.name_en, "category": m.category, "price": m.price,
                    "spicy": m.spicy, "allergens": list(m.allergens), "tags": list(m.tags),
                    "options": list(m.options), "desc_ko": m.desc_ko, "desc_en": m.desc_en, "sold_out": m.sold_out,
                }
                for m in sorted(self._items.values(), key=lambda m: m.id)
            ],
        }

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Menu) and self.to_dict() == other.to_dict()
