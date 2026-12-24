"""듣기. 손님의 말 가운데 '아는 말'을 규칙으로 알아듣는다. AI를 부르지 않는다.

    listen("글자가 너무 작아요", menu)            {"do": "bigger", "most": False}
    listen("비빔밥 하나랑 식혜 둘 주세요", menu)   {"do": "add", "items": [{"menu_id": "M005", "qty": 1}, {"menu_id": "M022", "qty": 2}]}
    listen("생일인데 뭐가 좋을까요?", menu)        None. 새 말이다. 화면 제작이 AI에게 묻는다

menu는 Menu.to_dict()의 모양이다.

말 전체가 아는 꼴일 때만 알아듣는다. 다른 말이 조금이라도 섞이면 새 말로 넘긴다.
틀리게 알아듣고 바로 답하는 것보다, 느리더라도 AI에게 묻는 것이 낫기 때문이다.

알아듣는 말
    bigger, smaller   글자를 키우거나 줄여 달라
    reset             글자를 처음 크기로 되돌려 달라
    lang              영어로, 한국어로
    pay               결제하겠다. 방법(카드, 휴대폰)을 함께 말하기도 한다
    cart              담은 것을 보여 달라
    menu              메뉴판을 보여 달라
    staff             직원을 불러 달라
    cancel            주문을 취소해 달라
    add               메뉴 이름과 개수. 여러 가지를 한꺼번에 말해도 된다
    open              메뉴 이름만 말했다
    which             말한 이름이 여러 메뉴에 들어 있다("찌개")
"""

from __future__ import annotations

import re

_DROP = re.compile(r"[\s.,!?~…·'\"’‘“”\-]+")
_SPLIT = re.compile(r"\s*(?:,|하고|이랑|랑|그리고|\band\b)\s*")

_OPEN = r"(?:저기요|여기요|저기|죄송한데|죄송하지만|혹시|그럼|그러면|이제|음|아|네|예)*"
_PLEASE = (
    r"(?:좀)?(?:해|봐)?(?:주세요|주실래요|주시겠어요|주시겠습니까|주십시오|줄래요|줘요|줘|드릴게요|할게요|할래요|하겠습니다|하고싶어요|하려고요"
    r"|부탁해요|부탁합니다|부탁드려요|부탁드립니다|되나요|돼요|될까요|이요|요)?"
)
_SUBJECT = r"(?:이|가|을|를|은|는|도)?"
_MUCH = r"(?:좀|너무|더|조금|많이|잘|아주|제일|가장|최대한)*"

# 한 덩어리로 맞아야 하는 꼴. 띄어쓰기와 문장 부호를 지우고 소문자로 바꾼 말에 대어 본다
_PATTERNS: list[tuple[str, dict, str]] = [
    # 글자를 크게
    ("bigger", {}, rf"(?:글씨|글자|글|화면|메뉴판){_SUBJECT}{_MUCH}(?:작아요?|작네요?|작은데요?|작습니다|안보여요?|안보이네요?|안보입니다)"),
    ("bigger", {}, rf"(?:화면이|글씨가|글자가)?{_MUCH}안보(?:여요?|이네요?|이는데요?|입니다)"),
    (
        "bigger", {},
        rf"(?:{_MUCH}안보(?:여요?|이네요?|이는데요?|여서|이니까)|눈이나빠서|눈이침침해서|글씨가작아서|글자가작아서)?"
        rf"(?:글씨|글자|글|화면)?{_SUBJECT}{_MUCH}(?:크게|키워|확대){_PLEASE}",
    ),
    ("bigger", {}, r"(?:canyoumakeit|makeit|makethe(?:text|font|letters))?(?:bigger|larger)(?:text|font|letters)?(?:please)?"),
    ("bigger", {}, r"(?:the)?(?:text|font|letters)(?:is|are)?(?:too|so)?small"),
    ("bigger", {}, r"ican(?:'|no)?t(?:read|see)(?:it|this|that|thetext)?"),
    # 글자를 작게
    ("smaller", {}, rf"(?:글씨|글자|글|화면){_SUBJECT}{_MUCH}(?:작게|줄여|커요?|크네요?|큰데요?){_PLEASE}"),
    ("smaller", {}, r"(?:makeit)?smaller(?:text|font|letters)?(?:please)?"),
    # 글자를 처음 크기로. 한 단계 줄이는 것이 아니라 키우기 전으로 되돌린다
    (
        "reset", {},
        rf"(?:글씨|글자|글)?(?:크기)?{_SUBJECT}(?:다시)?(?:원래대로|(?:원래|처음|보통|기본)(?:크기|글씨|글자)(?:로|대로))(?:되돌려|돌려|바꿔)?(?:놔)?{_PLEASE}",
    ),
    (  # "처음으로"만 말하면 첫 화면으로 가자는 말이다. 글자를 함께 말했을 때만 되돌리기로 듣는다
        "reset", {},
        rf"(?:글씨|글자|글)(?:크기)?{_SUBJECT}(?:다시)?"
        rf"(?:(?:원래|처음|보통|기본)(?:대로|처럼|으로)(?:되돌려|돌려|바꿔)?(?:놔)?|되돌려|돌려놔|원상복구){_PLEASE}",
    ),
    ("reset", {}, r"(?:putit|makeit|setit)?(?:backto)?(?:the)?(?:normal|original|default)(?:text|font)?size(?:please)?"),
    ("reset", {}, r"reset(?:the)?(?:text|font)(?:size)?(?:please)?"),
    # 언어
    ("lang", {"lang": "en"}, rf"영어(?:로|메뉴판?|로된메뉴판?)?{_SUBJECT}(?:보여|바꿔|있어|되|가능)?{_PLEASE}(?:있나요|있어요)?"),
    ("lang", {"lang": "en"}, r"(?:in|doyouhave|doyouspeak|canyouspeak|canihavean?|an?)?english(?:menu|version)?(?:please)?"),
    ("lang", {"lang": "ko"}, rf"(?:한국어|한국말|한글)(?:로)?{_SUBJECT}(?:보여|바꿔)?{_PLEASE}"),
    ("lang", {"lang": "ko"}, r"(?:in)?korean(?:menu|version)?(?:please)?"),
    # 결제
    ("pay", {"method": "card"}, rf"(?:신용|체크)?카드(?:로|결제)?(?:결제|계산)?{_PLEASE}"),
    ("pay", {"method": "mobile"}, rf"(?:휴대폰|핸드폰|폰|모바일|간편결제|페이)(?:으로|로)?(?:결제|계산)?{_PLEASE}"),
    ("pay", {"method": None}, rf"(?:이대로|이걸로|이렇게|다골랐어요|다골랐으니)?(?:결제|계산){_PLEASE}"),
    ("pay", {"method": None}, r"(?:canihavethe|the)?(?:check|bill)(?:please)?"),
    ("pay", {"method": None}, r"(?:i'?dliketo|iwantto|cani|canwe)?pay(?:now)?(?:please)?"),
    # 담은 것 보기
    ("cart", {}, rf"(?:제가|내가|지금)?(?:담은거|담은것|주문내역|주문한거|주문한것|장바구니|내주문){_SUBJECT}(?:보여|확인|볼게요|뭐예요|뭐죠)?{_PLEASE}"),
    ("cart", {}, r"(?:제가|내가|지금)?뭐담았(?:죠|어요|지|나요)"),
    ("cart", {}, r"(?:show|see)?(?:me)?(?:my)?(?:cart|order)(?:please)?"),
    # 메뉴판 보기
    ("menu", {}, rf"(?:전체)?(?:메뉴판?|메뉴전체|메뉴다){_SUBJECT}(?:다)?(?:보여|볼게요|뭐있어요|뭐가있어요)?{_PLEASE}"),
    ("menu", {}, rf"처음(?:으로|화면)(?:으로)?(?:돌아가|가)?{_PLEASE}"),
    ("menu", {}, r"(?:show|see)?(?:me)?(?:the)?(?:full|whole)?menu(?:please)?"),
    # 직원
    ("staff", {}, rf"(?:직원|사장님|종업원|점원|사람|담당자)(?:분)?{_SUBJECT}(?:좀)?(?:불러|호출|와){_PLEASE}"),
    ("staff", {}, r"직원호출"),
    ("staff", {}, r"(?:canyou)?(?:callthe|calla|call|ineeda|ineed)?(?:staff|waiter|server)(?:please)?"),
    # 취소
    ("cancel", {}, rf"(?:주문|이거)?{_SUBJECT}(?:전부|다|모두|그냥)?취소{_PLEASE}"),
    ("cancel", {}, r"cancel(?:my|the)?(?:order)?(?:please)?"),
]
_COMPILED = [(do, more, re.compile(rf"{_OPEN}(?:{pattern})")) for do, more, pattern in _PATTERNS]
_MOST = re.compile(r"아주|제일|가장|최대|엄청|훨씬|much|biggest|largest")

# 개수. '두'나 '세'만으로는 세지 않는다. 메뉴 이름의 끝 글자일 수 있다(고기만두)
_COUNTER = r"(?:개|그릇|잔|접시|병|판|인분|줄|공기|마리)"
_NUMBERS = {"한": 1, "두": 2, "세": 3, "네": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
_ALONE = {"하나": 1, "둘": 2, "셋": 3, "넷": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8, "아홉": 9, "열": 10}
_QTY = rf"(?:(?:{'|'.join(_NUMBERS)}){_COUNTER}|{'|'.join(_ALONE)}|\d{{1,2}}{_COUNTER}?)"
_WANT = (
    r"(?:주세요|주실래요|주시겠어요|줘요|줘|담아주세요|담아줘요?|담아요|넣어주세요|넣어줘|추가해주세요|추가해줘|추가요|추가|시킬게요|주문할게요|주문이요|주문"
    r"|먹을게요|할게요|부탁해요|부탁합니다|부탁드려요|로주세요|으로주세요|로할게요|으로할게요|이요|요)"
)
_TAIL = re.compile(rf"(?:을|를|은|는|도)?(?P<qty>{_QTY})?(?:만|씩)?(?P<want>{_WANT})?")
_EN_HEAD = re.compile(r"^(?:i'?dlike|iwouldlike|canihave|canweget|canwehave|i'?llhave|i'?lltake|iwant|wewant|giveme|getme)?")
_EN_QTY = {"an": 1, "a": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
_EN_COUNT = re.compile(rf"(?:{'|'.join(_EN_QTY)}|\d{{1,2}})(?=[a-z])")


def _flat(text: str) -> str:
    return _DROP.sub("", text.lower())


def _number(word: str | None) -> int:
    if not word:
        return 1
    digits = re.match(r"\d+", word)
    if digits:
        return int(digits.group())
    if word in _ALONE:
        return _ALONE[word]
    return next(value for name, value in _NUMBERS.items() if word.startswith(name))


def _named(name: str, menu: dict, exact: bool = False) -> list[str]:
    """그 이름의 메뉴. 이름이 똑같은 메뉴가 있으면 그것 하나, 없으면 이름에 그 말이 들어 있는 메뉴 모두."""
    if len(name) < 2:
        return []
    names = {item["id"]: (_flat(item["ko"]), _flat(item["en"])) for item in menu["items"]}
    same = [menu_id for menu_id, both in names.items() if name in both]
    if same or exact:
        return same
    return [menu_id for menu_id, both in names.items() if any(name in each for each in both)]


def _korean(flat: str, menu: dict) -> dict | None:
    """'이름 + 개수 + 달라는 말'로 나눠 본다. 이름이 메뉴판과 똑같이 맞는 나눔을 먼저 고른다."""
    for exact in (True, False):
        for cut in range(2, len(flat) + 1):
            tail = _TAIL.fullmatch(flat, cut)
            ids = _named(flat[:cut], menu, exact) if tail else []
            if ids:
                qty, want = tail.group("qty"), tail.group("want")
                return {"ids": ids, "qty": _number(qty), "want": bool(want or qty), "counted": bool(qty)}
    return None


def _english(flat: str, menu: dict) -> dict | None:
    """two bibimbap please"""
    rest = _EN_HEAD.sub("", flat)
    rest, please = re.subn(r"please$", "", rest)
    count = _EN_COUNT.match(rest)
    for cut in ([count] if count else []) + [None]:  # 'a'로 시작하는 이름일 수도 있다
        name = rest[cut.end():] if cut else rest
        ids = _named(name, menu) or _named(re.sub(r"e?s$", "", name), menu)
        if ids:
            word = cut.group() if cut else ""
            qty = int(_EN_QTY.get(word, word)) if word else 1
            return {"ids": ids, "qty": qty, "want": bool(please or rest != flat.removesuffix("please") or cut), "counted": bool(cut)}
    return None


def _piece(text: str, menu: dict) -> dict | None:
    """말 한 토막에서 메뉴 이름과 개수를 읽는다. 읽을 수 없으면 None."""
    flat = re.sub(rf"^{_OPEN}", "", _flat(text))
    if not flat:
        return None
    if re.fullmatch(r"[a-z0-9']+", flat):
        return _english(flat, menu)
    return _korean(flat, menu)


def listen(text: str, menu: dict) -> dict | None:
    """아는 말이면 그 뜻, 새 말이면 None."""
    if not isinstance(text, str) or not text.strip() or len(text) > 60:
        return None
    flat = _flat(text)
    for do, more, pattern in _COMPILED:
        if pattern.fullmatch(flat):
            heard = {"do": do, **more}
            if do in ("bigger", "smaller"):
                heard["most"] = bool(_MOST.search(flat))
            return heard

    pieces = [_piece(piece, menu) for piece in _SPLIT.split(text.strip()) if piece.strip()]
    if not pieces or any(piece is None for piece in pieces):
        whole = _piece(text, menu)  # 이름 안에 '하고' 같은 글자가 든 메뉴일 수도 있다
        if whole is None:
            return None
        pieces = [whole]
    if len(pieces) > 1 and not pieces[-1]["want"] and not all(piece["counted"] for piece in pieces):
        return None  # "된장찌개랑 김치찌개"는 달라는 말인지 견줘 달라는 말인지 알 수 없다
    if len(pieces) == 1:
        piece = pieces[0]
        if len(piece["ids"]) > 1:
            return {"do": "which", "menu_ids": piece["ids"], "qty": piece["qty"], "want": piece["want"]}
        if not piece["want"]:
            return {"do": "open", "menu_id": piece["ids"][0]}
    if any(len(piece["ids"]) != 1 for piece in pieces):
        return None  # 여러 가지를 말했는데 그 가운데 하나가 어느 메뉴인지 모호하다. 통째로 AI에게 넘긴다
    items: dict[str, int] = {}
    for piece in pieces:
        items[piece["ids"][0]] = items.get(piece["ids"][0], 0) + piece["qty"]
    return {"do": "add", "items": [{"menu_id": menu_id, "qty": qty} for menu_id, qty in items.items()]}
