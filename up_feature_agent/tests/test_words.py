"""조사 고르기 시험. 코스나 내 기능의 이름이 무엇으로 끝나든 고객에게 하는 말이 어색하지 않아야 한다."""

import pytest

from screen.words import PAIRS, josa

BOTH = ["은(는)", "이(가)", "을(를)", "과(와)", "(으)로"]  # 소리를 알 수 없을 때 PAIRS의 차례대로 붙는 것


@pytest.mark.parametrize(
    "pair, closed, open_",
    [("은/는", "헹굼은", "탈수는"), ("이/가", "헹굼이", "탈수가"), ("을/를", "헹굼을", "탈수를"), ("과/와", "헹굼과", "탈수와"), ("으로/로", "헹굼으로", "탈수로")],
)
def test_particle_follows_the_final_consonant(pair, closed, open_):
    assert (josa("헹굼", pair), josa("탈수", pair)) == (closed, open_)


@pytest.mark.parametrize(
    "word, particle", [("표준", "을"), ("끝", "을"), ("삶", "을"), ("밤 탈수 약하게 한 번", "을"), ("탈수 뒤 헹굼", "을"), ("헹굼 뒤 탈수", "를"), ("헹굼+탈수", "를")]
)
def test_only_the_last_letter_decides(word, particle):
    assert josa(word, "을/를") == word + particle


@pytest.mark.parametrize("word", ["물", "울", "겨울 이불", "빨래 널"])
def test_rieul_takes_ro_and_counts_as_a_final_consonant_for_the_rest(word):
    assert [josa(word, pair)[len(word) :] for pair in PAIRS] == ["은", "이", "을", "과", "로"]


@pytest.mark.parametrize(
    "word, whole",
    [
        ("'섬세'", "'섬세'를"),
        ("'표준'", "'표준'을"),
        ('"탈수"', '"탈수"를'),
        ("‘밤 헹굼’", "‘밤 헹굼’을"),
        ("“탈수”", "“탈수”를"),
        ("헹굼(강)", "헹굼(강)을"),
        ("[울 코스]", "[울 코스]를"),
        ("「이불」", "「이불」을"),
        ("'탈수 (약)' ", "'탈수 (약)' 을"),
        ("빨래 끝!", "빨래 끝!을"),
        ("살살~", "살살~을"),
        ("다 됐나요?", "다 됐나요?를"),
        ("울 코스.", "울 코스.를"),
    ],
)
def test_quotes_brackets_spaces_and_marks_at_the_end_are_skipped_and_the_particle_comes_after_them(word, whole):
    assert josa(word, "을/를") == whole


@pytest.mark.parametrize(
    "digit, sound",
    [("0", "영"), ("1", "일"), ("2", "이"), ("3", "삼"), ("4", "사"), ("5", "오"), ("6", "육"), ("7", "칠"), ("8", "팔"), ("9", "구")],
)
def test_number_at_the_end_is_read_by_its_korean_sound(digit, sound):
    word = f"울 코스 {digit}"
    assert [josa(word, pair)[len(word) :] for pair in PAIRS] == [josa(sound, pair)[1:] for pair in PAIRS]


@pytest.mark.parametrize(
    "word, whole",
    [("1200", "1200으로"), ("40", "40으로"), ("3", "3으로"), ("1", "1로"), ("7", "7로"), ("8", "8로"), ("95", "95로"), ("'울 코스 2.0'", "'울 코스 2.0'으로")],
)
def test_numbers_said_with_ro(word, whole):
    assert josa(word, "으로/로") == whole


@pytest.mark.parametrize("word", ["AI", "Night", "탈수 A", "울 100%", "헹굼+", "40℃", "ㅋㅋ", "２", "", "''", " "])
def test_word_whose_sound_cannot_be_told_gets_both_forms(word):
    assert [josa(word, pair)[len(word) :] for pair in PAIRS] == BOTH


@pytest.mark.parametrize("word", ["Soft 탈수", "AI 헹굼", "100% 울", "A+ 코스 3"])
def test_letters_before_the_end_do_not_matter(word):
    assert josa(word, "을/를")[len(word) :] in ("을", "를")


@pytest.mark.parametrize("pair", ["", "을", "를/을", "로/으로", "의", "은/는/이"])
def test_pair_it_does_not_know_is_an_error_not_a_guess(pair):
    with pytest.raises(ValueError):
        josa("탈수", pair)
