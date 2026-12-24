"""기능 꾸러미. feature.json, feature.py, scenes.json 세 파일로 저장한다. 같은 이름이 있으면 다음 버전으로 둔다."""

from __future__ import annotations

import ast
import json
import re
from collections.abc import Sequence
from pathlib import Path

from core.checker import APPLIANCES, load

NAME = re.compile(r"[a-z0-9]+(-[a-z0-9]+){0,5}")
RESERVED = re.compile(r"con|prn|aux|nul|com\d|lpt\d")  # Windows가 폴더 이름으로 못 쓰게 하는 것
# 제목과 고객의 말은 세탁기의 기록에 묶음마다 다시 적힌다. 끝없이 길면 기록 파일이 수십 MB가 되므로 한계를 둔다
MAX_TITLE = 200  # 지금까지 만든 제목은 20자를 넘지 않는다
MAX_MADE_FROM = 4000  # 고객의 말은 한 번에 400자까지이고 되묻기는 두 번이라, 모두 이어도 1,202자다


def save(
    folder: Path,
    name: str,
    title: str,
    code: str,
    scenes: Sequence[dict],
    made_from: str,
    appliances: Sequence[str] = ("washer",),
    improves: int | None = None,
) -> Path:
    """꾸러미를 folder/이름/v버전에 쓰고 그 폴더를 돌려준다. 검사기를 통과하지 못하는 코드와 너무 긴 글은 저장하지 않는다.

    improves는 이 버전이 고친 앞 버전이다. 고객이 새로 시켜 만든 것이면 None.
    """
    load(code, appliances)
    if len(title) > MAX_TITLE or len(made_from) > MAX_MADE_FROM:
        raise ValueError(f"제목은 {MAX_TITLE}자, 고객의 말은 {MAX_MADE_FROM}자까지만 됨")
    if not NAME.fullmatch(name) or RESERVED.fullmatch(name) or len(name) > 40:  # AI가 지은 이름이 폴더 이름이 되므로 다른 곳을 가리키지 못하게 한다
        name = "feature"
    versions = [int(old.name[1:]) for old in (folder / name).glob("v*") if old.name[1:].isdecimal()]
    version = max(versions, default=0) + 1
    target = folder / name / f"v{version}"
    target.mkdir(parents=True)
    card = {
        "featureId": name,
        "version": version,
        "improves": improves,
        "appliances": list(appliances),
        "title": title,
        "actions": used_actions(code, appliances),
        "code": "feature.py",
        "tests": "scenes.json",
        "madeFrom": made_from,
    }
    _write(target / "feature.json", json.dumps(card, ensure_ascii=False, indent=2) + "\n")
    _write(target / "feature.py", code.rstrip("\n") + "\n")
    _write(target / "scenes.json", json.dumps(list(scenes), ensure_ascii=False, indent=1) + "\n")
    return target


def used_actions(code: str, appliances: Sequence[str] = ("washer",)) -> list[str]:
    """코드가 부르는 동작의 이름. 여러 가전이면 모두 모은다."""
    known = {name for appliance in appliances for name in dir(APPLIANCES[appliance]) if not name.startswith("_")}
    return sorted({node.attr for node in ast.walk(ast.parse(code)) if isinstance(node, ast.Attribute)} & known)


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8", newline="\n")
