"""글자 크기와 줄 나눔 계산."""

from core.textsize import criteria, font_px, glyph_mm, px_per_mm, text_need, text_width, wrap


def test_screen_density():
    # 15.6인치 1920x1080은 1mm에 5.56픽셀쯤이다
    assert 5.5 < px_per_mm() < 5.6


def test_smallest_font_meets_the_criteria():
    need = criteria()["criteria"]["C1"]["min_mm"]
    assert glyph_mm(font_px(1.0)) >= need
    assert glyph_mm(font_px(1.0) - 1) < need  # 한 픽셀만 줄여도 기준에 못 미친다


def test_font_grows_with_scale():
    assert font_px(1.0) == 92
    assert font_px(1.5) == 138


def test_hangul_and_digit_width():
    assert text_width("가나다", 100) == 276  # 한글은 한 글자 0.92
    assert text_width("9,000원", 100, bold=True) == (590 * 4 + 326 + 920) / 10


def test_unknown_letter_is_counted_wide():
    assert text_width("漢", 100) == 100


def test_wrap_breaks_between_words():
    lines = wrap("드시고 싶은 것을 눌러 주세요.", 92, 700)
    assert lines == ["드시고 싶은 것을", "눌러 주세요."]
    assert all(text_width(line, 92) <= 700 for line in lines)


def test_wrap_breaks_a_word_longer_than_the_line():
    lines = wrap("가나다라마바사아자차", 100, 300)
    assert "".join(lines) == "가나다라마바사아자차"
    assert all(text_width(line, 100) <= 300 for line in lines)


def test_wrap_keeps_one_line_when_it_fits():
    assert wrap("된장찌개", 92, 1000) == ["된장찌개"]


def test_text_need():
    width, height = text_need("드시고 싶은 것을 눌러 주세요.", 92, 120, 700)
    assert height == 240
    assert width <= 700
