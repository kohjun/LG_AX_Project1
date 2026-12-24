"""data/ 폴더의 CSV를 읽는 곳. 규격 정답표와 연습용 문제만 읽는다.

본 채점용 문제와 정답(evals/exam/)은 여기서 읽지 않는다. 서비스 코드가 그 폴더를 열면
채점이 뜻을 잃기 때문이다.
"""

import csv
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def read(name: str) -> list[dict[str, str]]:
    """data/ 아래 CSV 하나를 줄마다 사전 하나로 읽는다. 빈 칸은 빈 글자로 남는다."""
    with open(DATA / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def cutout_specs() -> list[dict[str, str]]:
    """오븐이 들어갈 자리(개구부)의 폭, 높이, 깊이 규격."""
    return read("oven_cutout_answers.csv")


def other_specs() -> list[dict[str, str]]:
    """차단기, 하중, 제품 크기 같은 그 밖의 조건."""
    return read("oven_other_answers.csv")


def practice_questions() -> list[dict[str, str]]:
    return read("practice_questions.csv")


def practice_answers() -> list[dict[str, str]]:
    return read("practice_answers.csv")
