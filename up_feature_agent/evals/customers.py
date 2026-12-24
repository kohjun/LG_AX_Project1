"""가상 고객. 날마다 버릇대로 가상 세탁기를 돌려 사용 기록을 만든다. 스스로 고치기를 채점할 때 쓴다(계획서 5절).

고객 파일(customers_practice.json, customers_exam.json)에는 고객마다의 버릇과, 도중에 그 버릇이 바뀌는지가 적혀 있다.
에이전트(core, watch, maker, screen, store)는 이 파일도 이 모듈도 읽지 않는다. 에이전트가 보는 것은 여기서 나온 기록(Event)뿐이다.
규칙은 연습용 고객으로만 다듬는다. 본 채점용 고객은 점수를 낼 때만 쓰고, 그 내용을 보고 규칙을 고치지 않는다.

    uv run python -m evals.customers            고객 파일이 없으면 만든다. 있는 파일은 건드리지 않는다
    uv run python -m evals.customers practice   연습용 고객에게 어떤 신호가 언제 나오는지 본다
    uv run python -m evals.customers compare    연습용 씨앗으로 만든 고객 400명에게 규칙 후보들을 견준다

버릇이 바뀌는 고객은 넷 가운데 하나다.
    early   기능이 다 끝나기 전에 빨래를 꺼내러 오기 시작한다(출근이 당겨졌다)
    hand    돌릴 때마다 본체에서 값을 바꿔 맞추기 시작한다(옷이 상해서 탈수를 낮춘다)
    undo    기능을 켜고 며칠 만에 되돌린다
    later   끝나고 한참 뒤에야 꺼내기 시작한다. 기록에는 남지 않아 지금의 규칙으로는 알 수 없다
그대로인 고객에게도 가끔의 딴짓(slips)이 있고, 열에 셋쯤은 며칠만 달라졌다가 돌아온다(spell). 괜한 제안을 하는지 보려는 것이다.
"""

from __future__ import annotations

import json
import random
import sys
from collections.abc import Iterator
from functools import lru_cache
from statistics import median
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path

from core.checker import load
from core.washer import DAY, DAYS as WEEKDAYS, Scene, Washer
from watch.events import OFF, ON, Event, of_run
from watch.signals import BY_HAND, LATE, PLAN, RULE, UNDONE, Rule, Signal, find

HERE = Path(__file__).parent
FEATURES = HERE / "customer_features.json"
PRACTICE = HERE / "customers_practice.json"
EXAM = HERE / "customers_exam.json"
SETS = {PRACTICE: ("practice-1", 12, 6, "P"), EXAM: ("exam-1", 20, 10, "X")}  # 씨앗, 사람 수, 버릇이 바뀌는 사람 수, 이름 머리

FIRST = date(2027, 1, 4)  # 첫날. 월요일
LENGTH = 28  # 지켜보는 날 수
NOON = time(12)

KINDS, WEIGHTS = ("early", "hand", "undo", "later"), (45, 35, 10, 10)
WAITING = ("night-split-spin", "evening-finish")  # 기다렸다가 마저 하는 기능. 끝나기 전에 꺼내러 올 수 있다
HOURS = {"night-split-spin": (22, 23), "evening-finish": (8, 9, 10), "weight-rinse": (9, 13, 19, 20), "weekday-sound": (7, 10, 20, 21)}
OPENS = {"night-split-spin": ("06:20", "06:30", "06:40", "06:50"), "evening-finish": ("17:00", "17:15", "17:30", "17:40")}
HANDS = {  # 본체의 버튼으로 맞출 수 있는 값 가운데 기능이 정한 값과 다른 것
    "night-split-spin": (("rinse", 3), ("spin", 800), ("spin", 1000)),
    "evening-finish": (("rinse", 3), ("spin", 800), ("spin", 1200)),
    "weight-rinse": (("temp", 30), ("temp", 60), ("spin", 800), ("spin", 1200), ("rinse", 4)),
    "weekday-sound": (("rinse", 2), ("spin", 600), ("spin", 1000), ("spin", 1200)),
}


@dataclass(frozen=True)
class Feature:
    id: str
    title: str
    code: str
    version: int = 1


def standard(washer) -> None:
    """내 기능이 없을 때 돌리는 표준 코스."""
    washer.wash(60, 40)
    washer.rinse(2)
    washer.spin(1200, 8)


def features() -> dict[str, Feature]:
    return {one["id"]: Feature(one["id"], one["title"], one["code"]) for one in json.loads(FEATURES.read_text(encoding="utf-8"))}


def read(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


# 고객 만들기


def make(seed: str, count: int, changing: int, head: str) -> list[dict]:
    """씨앗이 같으면 늘 같은 고객들이 나온다. 누가 바뀌는지도 씨앗으로 정한다."""
    rng = random.Random(seed)
    who = set(rng.sample(range(count), changing))
    return [_one(rng, f"{head}{number + 1:02d}", seed, number in who) for number in range(count)]


def _one(rng: random.Random, name: str, seed: str, changes: bool) -> dict:
    kind = rng.choices(KINDS, WEIGHTS)[0] if changes else None
    feature = rng.choice(WAITING if kind in ("early", "later") else tuple(HOURS))
    low = rng.choice((2.0, 3.0, 4.0, 5.0))
    customer = {
        "id": name,
        "seed": f"{seed}:{name}",
        "feature": feature,
        "hour": rng.choice(HOURS[feature]),  # 늘 이 시각에 돌린다
        "often": rng.choice((1.0, 0.85, 0.7, 0.5)),  # 하루에 빨래를 돌릴 확률
        "load": [low, low + rng.choice((1.0, 2.0, 3.0))],
        "slips": rng.choice((0.0, 0.04, 0.08)),  # 돌리는 날에 평소와 다른 짓을 한 번 할 확률
        "on": 0,  # 기능을 켠 날
        "change": None,
        "spell": None,
    }
    if changes:
        day = rng.randint(8, 16)
        customer["change"] = {"day": day, "keeps": rng.choice((1.0, 0.9, 0.8)), **_way(rng, kind, feature)}
        if kind == "undo":
            customer["on"] = day - rng.randint(2, 6)  # 그 전에는 표준 코스를 쓴다
    elif rng.random() < 0.3:
        kind = rng.choice(("early", "hand") if feature in WAITING else ("hand",))
        customer["spell"] = {"from": rng.randint(4, 20), "days": rng.randint(3, 5), **_way(rng, kind, feature)}
    return customer


def _way(rng: random.Random, kind: str, feature: str) -> dict:
    if kind == "early":
        return {"does": kind, "open": rng.choice(OPENS[feature]), "jitter": rng.choice((3, 5, 8))}
    if kind == "hand":
        what, to = rng.choice(HANDS[feature])
        return {"does": kind, "what": what, "to": to}
    return {"does": kind}


# 고객의 하루


def day_of(customer: dict, d: int, feature: Feature | None) -> list[Event]:
    """d번째 날에 돌린 빨래에서 생긴 기록. feature는 그때 켜져 있는 내 기능이다(없으면 표준 코스로 돌린다).

    같은 고객의 같은 날은 늘 같게 나온다. 기능이 달라지면(새 버전) 같은 버릇이 그 기능에서 어떻게 보이는지가 나온다.
    """
    rng = random.Random(f"{customer['seed']}:{d}")
    if rng.random() >= customer["often"]:
        return []
    day = FIRST + timedelta(days=d)
    load_kg = round(rng.uniform(*customer["load"]) * 2) / 2
    way = _today(customer, d, rng)
    doors, hand = (), {}
    if feature is not None:  # 내 기능에 얽힌 버릇이다. 표준 코스에서는 나오지 않는다
        if way["does"] == "early":
            opened = (_minutes(way["open"]) + rng.randint(-way["jitter"], way["jitter"]) - customer["hour"] * 60) % DAY
            doors = ((opened, "door_open"), (opened + 2, "door_close"))  # 꺼내고 닫는다
        elif way["does"] == "sock":
            opened = rng.randint(3, 15)  # 빠뜨린 빨랫감을 넣으려고 시작하자마자 연다
            doors = ((opened, "door_open"), (opened + 1, "door_close"))
        elif way["does"] == "hand":
            hand = {way["what"]: way["to"]}
    scene = Scene(hour=customer["hour"], weekday=WEEKDAYS[day.weekday()], load_kg=load_kg, events=doors)
    if feature is None:
        return of_run(Washer(scene).run(standard), day, course="표준")
    return of_run(Washer(scene, hand).run(_program(feature.code)), day, feature.id, feature.version, feature.title)


@lru_cache(maxsize=64)
def _program(code: str):
    return load(code)


def _today(customer: dict, d: int, rng: random.Random) -> dict:
    """오늘은 어떻게 하는가. 바뀐 버릇이 먼저고, 그다음이 며칠짜리 딴짓, 그다음이 하루짜리 딴짓이다."""
    change, spell = customer["change"], customer["spell"]
    if change and d >= change["day"] and rng.random() < change["keeps"]:
        return change
    if spell and spell["from"] <= d < spell["from"] + spell["days"]:
        return spell
    if rng.random() < customer["slips"]:
        kinds = ("sock", "hand", "early") if customer["feature"] in WAITING else ("sock", "hand")
        return {"does": "sock"} if (kind := rng.choice(kinds)) == "sock" else _way(rng, kind, customer["feature"])
    return {"does": "usual"}


def life(customer: dict, known: dict[str, Feature], days: int = LENGTH) -> Iterator[tuple[int, list[Event]]]:
    """아무 제안도 받지 않았을 때의 나날. 날마다 그날 생긴 기록을 준다. 기능을 켜고 되돌리는 것은 그날 정오에 한다."""
    feature = known[customer["feature"]]
    change = customer["change"]
    off = change["day"] if change and change["does"] == "undo" else None
    for d in range(days):
        at = datetime.combine(FIRST + timedelta(days=d), NOON)
        before = customer["hour"] < NOON.hour  # 오늘 빨래를 정오 전에 돌리는가
        on = customer["on"] < d or (customer["on"] == d and not before)
        on = on and (off is None or d < off or (d == off and before))
        events = [Event(ON, at, feature.id, feature.version)] if d == customer["on"] else []
        ran = day_of(customer, d, feature if on else None)
        gone = [Event(OFF, at, feature.id, feature.version)] if d == off else []
        yield d, (ran + events + gone if before else events + gone + ran)


def live(customer: dict, known: dict[str, Feature], days: int = LENGTH) -> list[Event]:
    return [event for _, events in life(customer, known, days) for event in events]


def _minutes(clock: str) -> int:
    hour, minute = clock.split(":")
    return int(hour) * 60 + int(minute)


# 지켜보기


def watch(customer: dict, known: dict[str, Feature], days: int = LENGTH, rule: Rule | None = None) -> list[tuple[int, Signal]]:
    """아무 제안도 하지 않고 하루에 한 번 신호만 찾으면, 어떤 신호가 며칠째에 처음 나오는가.

    날마다 정오에, 전날까지 돌린 빨래의 기록으로 찾는다. 밤에 돌린 빨래도 그때는 끝나 있다.
    """
    return _first(list(life(customer, known, days)), rule)


def _first(lived: list[tuple[int, list[Event]]], rule: Rule | None) -> list[tuple[int, Signal]]:
    events: list[Event] = []
    seen: set[str] = set()
    found = []
    for d, today in lived:
        events += today
        for signal in find(events, datetime.combine(FIRST + timedelta(days=d + 1), NOON), rule):
            if signal.key not in seen:
                seen.add(signal.key)
                found.append((d + 1, signal))
    return found


def fits(customer: dict, day: int, signal: Signal) -> bool:
    """그 신호가 이 고객의 바뀐 버릇을 짚었는가."""
    change = customer["change"]
    if not change or day <= change["day"]:
        return False
    if change["does"] == "early":
        return signal.kind == LATE
    if change["does"] == "hand":
        return signal.kind == BY_HAND and (signal.ask["what"], signal.ask["to"]) == (change["what"], change["to"])
    return change["does"] == "undo" and signal.kind == UNDONE


def report(customers: list[dict]) -> str:
    """고객마다 버릇과 나온 신호. 연습용 고객에게만 쓴다."""
    known = features()
    lines, right, needless = [], 0, 0
    for customer in customers:
        found = watch(customer, known)
        change, spell = customer["change"], customer["spell"]
        if change:
            habit = f"{change['day']}일째부터 {_words(change)}"
            right += any(fits(customer, day, signal) for day, signal in found)
        else:
            habit = "그대로" + (f" ({spell['from']}일째부터 {spell['days']}일 동안만 {_words(spell)})" if spell else "")
            needless += bool(found)
        lines.append(f"{customer['id']}  {customer['feature']}, {customer['hour']}시, 하루 {customer['often']}\n      버릇: {habit}")
        lines += [f"      {day}일째 신호: {signal.kind} {signal.ask}" + ("  ← 맞음" if fits(customer, day, signal) else "") for day, signal in found]
    changing = sum(1 for customer in customers if customer["change"])
    lines.append(f"\n바뀐 고객 {changing}명 가운데 바뀐 버릇을 짚은 신호가 나온 사람 {right}명")
    lines.append(f"그대로인 고객 {len(customers) - changing}명 가운데 신호가 나온 사람 {needless}명")
    return "\n".join(lines)


CANDIDATES = {  # 견줄 규칙들. 이름은 표에 그대로 나온다
    "세 번 이어서 (계획서)": PLAN,
    "네 번 이어서": Rule(times=4),
    "다섯 번 이어서": Rule(times=5),
    "세 번 이어서 + 이레 넘게": Rule(days=7),
    "3분의 2 넘게 + 닷새 넘게": Rule(share=(2, 3), days=5, lately=2),
    "3분의 2 넘게 + 이레 넘게 (지금)": RULE,
    "4분의 3 넘게 + 이레 넘게": Rule(share=(3, 4), days=7, lately=2),
    "3분의 2 넘게 + 열흘 넘게": Rule(share=(2, 3), days=10, lately=2),
}


def pool(sets: int = 20) -> list[dict]:
    """규칙을 견줄 때 쓰는 연습용 고객 여럿. 본 채점용과 씨앗이 다르다."""
    return [customer for number in range(sets) for customer in make(f"practice-pool-{number}", 20, 10, f"Q{number:02d}-")]


def longer(customers: list[dict], low: int, high: int) -> list[dict]:
    """며칠짜리 딴짓이 더 오래가는 세계의 같은 고객들. 규칙이 고객을 만든 가정에 얼마나 기대는지 볼 때 쓴다."""
    rng = random.Random(f"longer:{low}:{high}")
    spells = [{**one["spell"], "days": rng.randint(low, high), "from": min(one["spell"]["from"], LENGTH - 1 - high)} if one["spell"] else None for one in customers]
    return [{**one, "spell": spell} for one, spell in zip(customers, spells)]


def looser(customers: list[dict], keeps: tuple[float, ...]) -> list[dict]:
    """바뀐 버릇이 더 들쭉날쭉한 세계의 같은 고객들."""
    rng = random.Random(f"looser:{keeps}")
    changes = [{**one["change"], "keeps": rng.choice(keeps)} if one["change"] else None for one in customers]
    return [{**one, "change": change} for one, change in zip(customers, changes)]


WORLDS = {  # 고객을 만든 가정을 바꿔 본 세계들
    "만든 그대로 (딴짓 3~5일, 바뀐 버릇은 열에 여덟아홉 번)": lambda customers: customers,
    "며칠짜리 딴짓이 6~10일로 길 때": lambda customers: longer(customers, 6, 10),
    "며칠짜리 딴짓이 10~14일로 길 때": lambda customers: longer(customers, 10, 14),
    "바뀐 버릇이 열에 예닐곱 번만 보일 때": lambda customers: looser(customers, (0.6, 0.7)),
}


def tally(rule: Rule | None, lives: list[tuple[dict, list]]) -> dict:
    """지켜보기만 했을 때 이 규칙이 낸 신호를 센다. lives는 (고객, 그 고객의 나날)의 목록."""
    right, needless, other, waits = 0, 0, 0, []
    for customer, lived in lives:
        found = _first(lived, rule)
        good = [day for day, signal in found if fits(customer, day, signal)]
        if customer["change"]:
            right += bool(good)
            other += any(not fits(customer, day, signal) for day, signal in found)
            waits += [good[0] - customer["change"]["day"]] if good else []
        else:
            needless += bool(found)
    changing = sum(1 for customer, _ in lives if customer["change"])
    return {"changing": changing, "same": len(lives) - changing, "right": right, "needless": needless, "other": other, "wait": median(waits) if waits else None}


def compare(rules: dict[str, Rule] | None = None, customers: list[dict] | None = None, days: int = LENGTH) -> str:
    """연습용 고객에게 규칙 후보마다 신호가 어떻게 나오는지. 아무 제안도 하지 않고 지켜보기만 한 것이다."""
    rules, customers, known = rules or CANDIDATES, customers or pool(), features()
    lives = [(customer, list(life(customer, known, days))) for customer in customers]
    lines = [f"{'규칙':<28}{'맞는 신호':>9}{'괜한 신호':>9}{'바뀐 고객에게 딴 신호':>15}{'걸린 날(가운데)':>12}"]
    for name, rule in rules.items():
        got = tally(rule, lives)
        wait = "-" if got["wait"] is None else f"{got['wait']:.0f}"
        lines.append(f"{name:<28}{got['right'] / got['changing']:>9.0%}{got['needless'] / got['same']:>9.0%}{got['other'] / got['changing']:>15.0%}{wait:>12}")
    return "\n".join(lines)


def worlds() -> str:
    """가정을 바꾼 세계마다 규칙 후보를 견준 표."""
    customers = pool()
    kinds = {kind: sum(1 for customer in customers if customer["change"] and customer["change"]["does"] == kind) for kind in KINDS}
    changing = sum(kinds.values())
    lines = [f"연습용 고객 {len(customers)}명을 {LENGTH}일 동안 지켜봄: 바뀜 {changing}명, 그대로 {len(customers) - changing}명"]
    lines.append("바뀐 버릇의 갈래: " + ", ".join(f"{kind} {count}명" for kind, count in kinds.items()) + " (later는 기록에 남지 않아 어떤 규칙으로도 알 수 없음)")
    for name, change in WORLDS.items():
        lines += ["", f"[{name}]", compare(customers=change(customers))]
    return "\n".join(lines)


def _words(way: dict) -> str:
    if way["does"] == "early":
        return f"{way['open']}쯤 꺼냄"
    if way["does"] == "hand":
        return f"본체에서 {way['what']}를 {way['to']}으로 맞춤"
    return {"undo": "기능을 되돌림", "later": "끝나고 한참 뒤에 꺼냄"}[way["does"]]


def main(arguments: list[str]) -> int:
    if arguments == ["practice"]:
        print(report(read(PRACTICE)))
        return 0
    if arguments == ["compare"]:
        print(worlds())
        return 0
    if arguments:
        print("쓸 수 있는 말: (없음) 고객 파일 만들기, practice 연습용 고객의 신호 보기, compare 규칙 후보 견주기")
        return 2
    for path, (seed, count, changing, head) in SETS.items():
        if path.exists():
            print(f"이미 있음: {path.name}")
            continue
        path.write_text(json.dumps(make(seed, count, changing, head), ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
        print(f"만듦: {path.name} ({count}명, 그 가운데 {changing}명은 도중에 버릇이 바뀜)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
