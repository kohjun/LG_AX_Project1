"""얼려 둔 BUILD 01의 화면. 틀과 자리 계산을 고쳐도 화면은 한 글자도 달라지지 않아야 한다."""

import json

from core.draw import ICONS
from core.frame import BAR_H, WORDS
from tests import frozen


def test_build01_pages_are_what_they_were():
    """얼려 둔 쪽마다 HTML과 놓인 것이 고치기 전 그대로다. 받지 않던 설계서는 같은 까닭으로 받지 않는다."""
    old = json.loads(frozen.FILE.read_text(encoding="utf-8"))
    now = frozen.frozen()
    bad = frozen.differences(old, now)
    assert not bad, f"{len(bad)}가지가 달라짐: {bad[:8]}"
    assert len(old) == len(frozen.pages()) + len(frozen.refused())


def split_notice(screen) -> bool:
    return any(text.where == "split의 안내" for text in screen.texts)


def qty_without(screen, button: str) -> bool:
    wheres = [target.where for target in screen.targets]
    return any(where.endswith("의 빼기") for where in wheres) and not any(where.endswith(button) for where in wheres)


def single_share(screen) -> bool:
    alone = WORDS["to_pay"][screen.lang == "en"]
    return any(kind == "share" for kind, _, _ in screen.amounts) and any(text.text.startswith(alone) for text in screen.texts)


def bar_total_without_its_word(screen) -> bool:
    bar = [text for text in screen.texts if text.y >= screen.height - BAR_H]
    word = WORDS["total"][screen.lang == "en"]
    return any(text.lock == "total" for text in bar) and not any(text.text == word for text in bar)


def says_what_was_paid(screen) -> bool:
    return any(kind == "paid" for kind, _, _ in screen.said)


def menu_without_a_picture(screen) -> bool:
    return any(item.kind == "icon" and item.icon not in ICONS for item in screen.items)


def test_the_frozen_pages_reach_what_the_first_snapshot_missed():
    """처음 떠 둔 434쪽이 가 보지 못한 갈림길을 corner 묶음이 정말로 지나간다."""
    shots = {page.name: page.screen for page in frozen.pages("corner")}
    for lang in ("ko", "en"):
        assert split_notice(shots[f"corner split notice {lang} #0"])
        assert qty_without(shots[f"corner qty max {lang} #0"], "의 늘리기")  # 끝까지 찬 줄에는 +가 없다
        assert qty_without(shots[f"corner qty one {lang} #0"], "의 줄이기")  # 한 개뿐인 줄에는 −가 없다
        assert single_share(shots[f"corner single share {lang} #0"])
        assert single_share(shots[f"corner single share methods {lang} #0"])
        assert says_what_was_paid(shots[f"corner paid blank {lang} #0"])  # 건네는 말의 {paid}
        assert menu_without_a_picture(shots[f"corner no picture {lang} #0"])  # 그림이 없는 분류는 cat-other로 그린다
    assert bar_total_without_its_word(shots["corner big total ko #0"])
    assert not bar_total_without_its_word(shots["corner big total en #0"])  # 영어는 짧아서 "Total"이 남는다
    assert all(page.screen.short == [] for page in frozen.pages("corner"))

    first = [page.screen for page in frozen.pages("golden")]
    assert first
    for missed in (split_notice, lambda screen: qty_without(screen, "의 늘리기"), single_share, bar_total_without_its_word,
                   says_what_was_paid, menu_without_a_picture):
        assert not any(missed(screen) for screen in first)

    # 가리킨 화면과 아무렇게나 지은 설계서도 들어 있다
    assert len(frozen.pages("pointed")) > 1000 and len(frozen.pages("random")) > 1000 and len(frozen.refused()) > 100
