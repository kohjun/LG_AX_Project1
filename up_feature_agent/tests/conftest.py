"""모든 시험에 걸리는 준비."""

import pytest


@pytest.fixture(autouse=True)
def no_real_records(monkeypatch):
    """시험은 진짜 데이터베이스에 요청을 적지 않는다. 이 컴퓨터에 .env가 있어도 화면이 기록을 잇지 않게 한다."""
    monkeypatch.setenv("UP_DATABASE_URL", "off")
