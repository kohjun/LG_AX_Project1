"""돈 계산. 금액은 언제나 원 단위의 정수다."""

from __future__ import annotations


def is_amount(value: object) -> bool:
    """0 이상의 정수인가. True와 False, 9000.0 같은 소수는 금액이 아니다."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def won(amount: int, lang: str = "ko") -> str:
    """9000 -> '9,000원'. 영어 화면에서는 '₩9,000'"""
    return f"₩{amount:,}" if lang == "en" else f"{amount:,}원"


def split_evenly(total: int, parts: int) -> list[int]:
    """합계를 똑같이 나눈다. 남는 원은 앞사람부터 1원씩 더 낸다.

    나눈 몫을 모두 더하면 언제나 합계와 같다.
    """
    if not is_amount(total) or not is_amount(parts) or parts < 1:
        raise ValueError(f"나눌 수 없음: 합계 {total!r}, 사람 수 {parts!r}")
    share, left = divmod(total, parts)
    return [share + 1 if i < left else share for i in range(parts)]
