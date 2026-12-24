"""고객에게 하는 말에 쓰는 낱말. 이름 뒤에 붙는 조사를 그 이름의 끝소리에 맞게 고른다.

코스와 내 기능의 이름은 고객과 AI가 짓는다. 무엇으로 끝날지 모르므로 '을'이나 '은'을 문장에 미리 적어 둘 수 없다.
"""

from __future__ import annotations

PAIRS = ("은/는", "이/가", "을/를", "과/와", "으로/로")  # 받침이 있을 때/없을 때
SILENT = " \t\n'\"`‘’“”()[]{}<>〈〉《》「」『』.,!?~…"  # 소리가 없어 건너뛰는 글자: 빈칸, 따옴표, 괄호, 문장 부호
DIGITS = "영일이삼사오육칠팔구"  # 숫자는 읽는 소리로 본다. 10, 100처럼 0으로 끝나는 수(십, 백)도 영처럼 받침이 있다
RIEUL = 8  # 받침 ㄹ의 번호


def josa(word: str, pair: str) -> str:
    """word 뒤에 맞는 조사를 붙여 돌려준다. pair는 "은/는", "이/가", "을/를", "과/와", "으로/로" 가운데 하나.

    word의 마지막 한글 글자에 받침이 있으면 앞의 것, 없으면 뒤의 것을 붙인다. "으로/로"만 ㄹ 받침에도 "로"다(탈수로, 헹굼으로, 물로).
    따옴표로 감싼 이름은 감싼 채로 넘긴다. 끝의 따옴표, 괄호, 빈칸, 문장 부호는 건너뛰고 보며 조사는 그 뒤에 붙는다: josa("'섬세'", "을/를") == "'섬세'를".
    숫자로 끝나면 읽는 소리로 본다: "코스 2"는 "코스 2를", "1200"은 "1200으로".
    영어 글자나 +, % 같은 기호로 끝나면 소리를 알 수 없다. 그때는 둘 다 적는다: "AI을(를)", "AI(으)로".
    """
    if pair not in PAIRS:
        raise ValueError(f"모르는 조사: {pair}")
    closed, open_ = pair.split("/")
    final = _final(word)
    if final is None:
        return word + ("(으)로" if pair == "으로/로" else f"{closed}({open_})")
    if pair == "으로/로" and final == RIEUL:
        return word + open_
    return word + (closed if final else open_)


def _final(word: str) -> int | None:
    """마지막 소리의 받침 번호. 받침이 없으면 0, 소리를 알 수 없으면 None."""
    last = word.rstrip(SILENT)[-1:]
    if last and last in "0123456789":
        last = DIGITS[int(last)]
    return (ord(last) - ord("가")) % 28 if "가" <= last <= "힣" else None
