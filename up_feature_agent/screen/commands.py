"""짧은 말로 본체 움직이기. "문 열어 줘", "40도로 맞추고 시작해" 같은 말은 버튼을 누른 것과 같다.

말 전체가 아는 말일 때만 알아듣는다. 조금이라도 다른 말이 섞이면 None을 주고, 그 말은 새 기능 만들기로 간다.
아는 말이면 말한 순서대로 한 가지씩 한다. 뒤의 말은 앞의 말이 바꿔 놓은 세탁기에 대고 하고, 하지 못한 말이 나오면 거기서 그친다.
멈추라는 말만은 넉넉하게 듣는다. 도는 세탁기 앞에서 그 말을 놓치면 세탁기는 계속 돌고, 말은 새 기능 만들기로 가 버린다.
"""

from __future__ import annotations

import re
from dataclasses import replace

from maker.gaps import COUNTS
from screen.machine import BUILT_IN, RINSES, Course, Machine
from screen.words import josa

Step = tuple  # 알아들은 말 한 가지: 할 일(_press, _undo, _set, _choose, _tell)과 그 일에 줄 것
Names = list[tuple[Course, re.Pattern[str]]]

LEAD = r"(?:(?:야|제발|지금|이제|바로|당장|얼른|어서|일단)\s+)*"  # 뜻을 바꾸지 않는 앞말. '빨리'는 세게 돌리라는 말일 수 있어 넣지 않는다
PLEASE = re.compile(r"(?:해)?\s*(?:주십시오|주시겠어요|주실래요|주세요|줄래요?|줘요?|주라|요|(?<=[춰꿔켜꺼어아려해])라)$")
AND = {"맞추": "맞춰", "바꾸": "바꿔", "멈추": "멈춰", "돌리": "돌려", "고르": "골라", "켜": "켜", "끄": "꺼", "닫": "닫아", "열": "열어", "하": "해"}
END = r"(?:(?<![!?])[!?]++|(?<!\.)\.(?!\.))(?=\s|$)"  # 문장이 끝나는 곳. 2.0의 점이나 말줄임표는 아니다
JOIN = re.compile(rf"(?:({'|'.join(AND)})고(?=[\s,]|$)|,(?!(?<=\d,)\d{{3}}(?!\d))|그리고|{END})\s*")  # 말과 말 사이. 1,200의 쉼표는 아니다
WORK = re.compile(r"(?:\d|번|회|도|℃|rpm)\s*하고\s*$", re.IGNORECASE)  # "헹굼 세 번 하고": 값을 맞추라는 말 없이 그 일을 하라고만 했다
SET = r"(?:\s*(?:으로|로))?(?:\s*(?:맞춰|바꿔|설정|골라))?(?:\s*(?:해|하))?"
DIGITS = r"\d{1,3}(?:,\d{3})+|\d+"
NUMBER = "|".join(COUNTS)
HALT = r"멈춰|멈추세요?|멈춤|(?:일시\s*)?(?:정지|중지|중단)|스톱|스탑|stop|그만(?:\s*돌려)?|잠깐만?|잠시만?"  # 멈추라는 말
CALL = r"(?<!\w)(?:아+|어서|어+|야+|빨리|제발|지금|이제|바로|당장|얼른|일단|좀)(?!\w)"  # 그 앞뒤 어디에나 붙는 말. 낱말로 떨어져 있어야 한다
WHAT = r"(?:세탁기|세탁|빨래|작동)(?:를|을)?"  # 멈출 것. 멈추라는 말 앞에만 온다: "세탁 그만"은 멈추라는 말이고 "잠깐만 세탁해 줘"는 바라는 말이다
TAIL = r"해|하세요?|라|시켜|둬|봐|줘|주세요|요"  # 멈추라는 말 뒤에만 붙는 끝말
GAP = r"[\s,.!?~…]*+"
# 도는 세탁기 앞에서 급하게 하는 말이다. 멈추라는 말에 "빨리", "제발", "좀 … 봐" 같은 말만 붙었으면 멈춘다.
# "멈춰 멈춰"처럼 거듭해도, "잠깐만"이라고만 해도 된다. 다른 말이 하나라도 섞이면("그만 좀 시끄럽게 해 줘") 아니다.
# 한 번 지나간 말은 되돌아가 다시 나누지 않는다(*+). 같은 말을 수만 번 거듭한 긴 글에도 곧바로 답한다
ONCE = rf"(?:(?:{CALL}|{WHAT}){GAP})*+(?:{HALT})(?:{GAP}(?:{TAIL}|{CALL}))*+"
STOP = rf"{ONCE}(?:{GAP}{ONCE})*+"
HALTS = re.compile(rf"{STOP}(?=\s*(?:[,.!?…]|$))", re.IGNORECASE)  # 말머리의 멈추라는 말. "멈춰! 멈춰! 제발!"처럼 끊어 말해도 한마디다
URGENT = re.compile(rf"{STOP}\s*[.!?]", re.IGNORECASE)  # 멈추라는 문장으로 시작하는 말: "멈춰! 물이 새!"

PRESSES = {
    "on": re.compile(r"(?:전원|세탁기)?\s*(?:을|를)?\s*켜"),
    "off": re.compile(r"(?:전원|세탁기)?\s*(?:을|를)?\s*(?:꺼|끄)"),
    "go": re.compile(r"(?:(?:세탁기|빨래|세탁)\s*(?:를|을)?\s*)?(?:(?:이어서|다시|계속)\s*)?(?:시작|돌려|이어서|계속)(?:해)?"),
    "stop": re.compile(STOP, re.IGNORECASE),
    "open": re.compile(r"문\s*을?\s*좀?\s*열어"),
    "close": re.compile(r"문\s*을?\s*좀?\s*닫아"),
}
UNDO = re.compile(r"(?:(?:방금|마지막|지난)\s*)?(?:(?:설치한|넣은|만든)\s*)?(?:(?:업데이트|기능|설치|것|거)\s*(?:를|을)?\s*)?(?:되돌려|되돌리기(?:\s*해)?)")
TEMP = re.compile(rf"(?:물\s*)?(?:온도\s*(?:를|는)?\s*({DIGITS})\s*(?:도|℃)?|({DIGITS})\s*(?:도|℃)){SET}")
RINSE = re.compile(rf"헹굼\s*(?:횟수\s*)?(?:을|를|은|는)?\s*({DIGITS}|{NUMBER})\s*(?:번|회){SET}")
SPIN = re.compile(rf"탈수\s*(?:(?:세기|속도)\s*)?(?:를|는)?\s*({DIGITS})\s*(?:rpm)?{SET}", re.IGNORECASE)
VALUES = {"temp": TEMP, "rinse": RINSE, "spin": SPIN}
LIMITS = {"temp": (20, 95), "rinse": (RINSES[0], RINSES[-1]), "spin": (200, 1400)}

PICK = re.compile(r"(?P<kind>코스|기능)?\s*(?:(?P<to>으로|로)|을|를)?\s*(?P<verb>골라|바꿔|맞춰|켜|선택|돌려|시작)?(?:해)?")  # 코스 이름 뒤에 오는 말
BEGIN = ("돌려", "시작")
PLUS = r"(?:플러스|더하기|하고|이랑|랑|과|와)?"  # 이름 속의 +를 소리 내어 읽는 말
MISSED = "뒤에 한 말은 알아듣지 못했어요. 다시 말해 주세요."


def obey(text: str, machine: Machine, minute: int | None = None, seen: int | None = None) -> str | None:
    """아는 말이면 그대로 하고 한 일을 돌려준다. 아니면 아무것도 하지 않고 None.

    minute는 도는 중일 때 화면이 보여 주던 시각이다. seen은 되돌리라는 말에만 쓴다: 그 말을 할 때 화면이 보여 주던 세탁기의 모습(설정 번호).
    """
    text = " ".join(text.split())
    plan = _plan(text, _names(machine.courses()))
    if machine.run is not None and machine.run.playing and (plan or [])[:1] != [(_press, "stop")]:
        plan = _halt(text) or plan  # 도는 중에 멈추라고 한 말이면, 내 기능의 이름으로 읽혔어도 뒤의 말을 몰라도 멈춘다
    if not plan:
        return None
    said = []
    for do, *what in _aimed(plan):
        if do is _undo:  # 고객이 보던 모습은 첫 되돌리기에만 견준다. 거듭 되돌릴 때 그다음은 이 말이 스스로 바꿔 놓은 세탁기다
            what, seen = [seen], None
        answer, done = do(machine, *what, minute)
        said.append(answer)
        if not done:  # 하지 못한 일이 있으면 뒤의 말은 하지 않는다. 답의 글이 아니라 세탁기에 일어난 일로 가린다
            break
    return " ".join(part for part in said if part)


def stops(text: str) -> bool:
    """도는 세탁기에 대고 하면 멈추는 말인가. 이것이 참인 말을 도는 세탁기에 obey로 넘기면 반드시 멈춘다.

    멈추라는 말뿐이거나("멈춰 멈춰!", "빨리 좀 멈춰 주세요"), 멈춤으로 시작해 이어 말한 명령이거나("멈추고 문 열어 줘"),
    멈추라는 문장으로 시작하는 말이다("멈춰! 물이 새!"). 내 기능의 이름은 모르는 채로 가린다.
    """
    return _halt(" ".join(text.split())) is not None


def _halt(text: str) -> list[Step] | None:
    """멈추라는 말이면 그 말이 하라는 일들. 아니면 None. 기본 코스의 이름만 안다."""
    plan = _plan(text, _names(BUILT_IN))
    if plan is None and URGENT.match(text):  # 다 알아듣지는 못했다. 그래도 첫 문장이 멈추라는 말이면 멈추고, 못 알아들었다고 말한다
        return [(_press, "stop"), (_tell, MISSED)]
    return plan if plan and plan[0] == (_press, "stop") else None


def _plan(text: str, names: Names) -> list[Step] | None:
    """말을 앞에서부터 한 가지씩 떼어 알아듣는다. 하나라도 모르는 말이면 None. 세탁기는 건드리지 않는다."""
    plan, at, work = [], 0, None  # work: 바로 앞에서 '하고'로만 말한 값(temp, rinse, spin)
    while at < len(text):
        steps, after = _read(text, at, names)
        if steps is None:
            return None
        if work and steps and steps[0][0] is _choose and _skips(steps[0][1], work):
            return None  # "헹굼 세 번 하고 탈수 돌려 줘"는 헹굼을 하고 나서 탈수를 하라는, 버튼에 없는 일을 바라는 말이다
        if steps:
            work = steps[-1][1] if steps[-1][0] is _set and WORK.search(text, at, after) else None
        for step in steps:
            if step not in plan[-1:] or step[0] is _undo:  # "전원 켜, 전원 켜 줘"처럼 거듭한 말은 한 번만 한다. 되돌리기만은 거듭한 만큼 한다
                plan.append(step)
        at = after
    return plan


def _read(text: str, at: int, names: Names) -> tuple[list[Step] | None, int]:
    """at에서 시작하는 말이 하라는 일들과, 그다음 말이 시작하는 곳. 모르는 말이면 일들 대신 None. 빈 말이면 빈 목록.

    이음말('~고', 쉼표, 그리고, 문장의 끝)에서 나누되, 코스 이름으로 시작하면 먼저 그 이름이 끝난 뒤에서 이음말을 찾는다.
    내 기능의 이름에는 쉼표도 '켜고'도 들 수 있어서, 무턱대고 나누면 그 기능은 이름으로 부를 수 없다.
    """
    named = max([at, *(match.end() for _, name in names if (match := name.match(text, at)))])
    order, after = _cut(text, at, named)
    step = _understand(order, names)
    if step and step[0] is _choose and step[2]:  # 이름을 불러 돌리라는 말이 무엇보다 먼저다
        return [step], after
    if halt := HALTS.match(text, at):
        return [(_press, "stop")], halt.end()
    if (step is None or step[0] is _choose) and (cut := JOIN.search(text, at)) and cut.start() < named:
        # 이름을 불러 돌리라는 말이 아닌데 이름 안에 이음말이 있다. 거기서 나눈 말이 모두 아는 말이면 그렇게 읽는다.
        # '문 닫고 시작'이라는 기능이 있어도 "문 닫고 시작해 줘"는 문을 닫고 시작하라는 말이다
        if inside := _inside(text, at, after, names):
            return inside
    if step is None and _plain(order):
        return None, after
    return [step] if step else [], after


def _cut(text: str, at: int, look: int) -> tuple[str, int]:
    """at에서 시작하는 말 한 가지와, 그다음 말이 시작하는 곳. 이음말은 look부터 찾는다. '맞추고'는 '맞춰'로 돌려놓는다."""
    cut = JOIN.search(text, look)
    if cut is None:
        return text[at:], len(text)
    return text[at : cut.start()] + AND.get(cut.group(1), ""), cut.end()


def _inside(text: str, at: int, end: int, names: Names) -> tuple[list[Step], int] | None:
    """at에서 end까지를 이음말마다 나눠 알아들은 일들과, 그다음 말이 시작하는 곳. 모르는 말이 섞였으면 None."""
    steps = []
    while at < end:
        order, at = _cut(text, at, at)
        step = _understand(order, names)
        if step is None and _plain(order):
            return None
        steps += [step] if step else []
    return (steps, at) if steps else None


def _understand(order: str, names: Names) -> Step | None:
    """한 가지 말이 하라는 일. 모르는 말이면 None.

    이름을 불러 돌리라는 말을 가장 먼저 본다. 휴대폰이 권하는 "<이름> 시작해 줘"는 이름이 '빨래'든 '지금'이든 그 기능을 돌려야 한다.
    이름을 불러 고르기만 하는 말은 가장 나중이다. '정지'라는 기능이 있어도 "정지"는 멈추라는 말이다.
    """
    course, begin = _named(order.strip(), names)
    if course and begin:
        return _choose, course, True
    plain = _plain(order)
    for name, pattern in PRESSES.items():
        if pattern.fullmatch(plain):
            return _press, name
    if UNDO.fullmatch(plain):
        return (_undo,)
    for name, pattern in VALUES.items():
        if match := pattern.fullmatch(plain):
            return _set, name, _number(next(filter(None, match.groups())))
    return (_choose, course, False) if course else None


def _plain(order: str) -> str:
    """문장 부호와 '좀', 앞말, 높임말 끝을 떼어 낸 말."""
    order = re.sub(r"[.!?~…]|(?<!\S)좀(?!\S)", " ", order)
    return PLEASE.sub("", re.sub(rf"^{LEAD}", "", " ".join(order.split()))).strip()


def _number(word: str) -> int:
    """말한 수. 아홉 자리까지만 읽는다. 그보다 긴 수는 어차피 한계 밖이고, 끝없이 긴 수는 int()가 읽지 못한다."""
    return COUNTS.get(word) or int(word.replace(",", "").lstrip("0")[:9] or 0)


def _skips(course: Course, work: str) -> bool:
    """그 코스가 그 일(세탁, 헹굼)을 아예 하지 않는가. 내 기능은 만들 때 정한 일만 한다."""
    return course.mine or (work == "temp" and not course.wash) or (work == "rinse" and not course.rinses)


def _aimed(plan: list[Step]) -> list[Step]:
    """값을 맞추는 말마다 그 값을 쓸 코스를 붙인다. 같은 말 안에서 그 뒤에, 다음에 시작하기 전까지 마지막으로 고르는 코스다. 없으면 None.

    "탈수 1400으로 맞추고 섬세 돌려 줘"의 1400은 섬세 코스에 하는 말이다. 지금 고른 코스에 물으면 맞췄다고 해 놓고 그렇게 돌지 않는다.
    """
    course, aimed = None, []
    for step in reversed(plan):
        if step == (_press, "go") or (step[0] is _choose and step[2]):
            course = None  # 여기서 시작한다. 이보다 앞의 값은 이때 고른 코스가 쓴다
        if step[0] is _choose and course is None:
            course = step[1]
        aimed.append((*step, course) if step[0] is _set else step)
    return aimed[::-1]


# 코스 이름 ------------------------------------------------------------------


def _names(courses: list[Course]) -> Names:
    """코스마다 그 이름으로 시작하는 말을 찾는 식. 앞에 있는 것부터 본다: 적힌 그대로가 먼저, 소리 나는 대로가 다음이고, 그 안에서는 긴 이름부터.

    소리 나는 글자가 하나도 없는 이름(빈 이름, 부호뿐인 이름)은 부를 수 없으므로 뺀다. 빼지 않으면 "골라 줘" 같은 토막말이 그 기능을 고른다.
    글자 사이의 빈틈은 한 번 지나가면 되돌아가 다시 나누지 않는다(*+). '면+++울'처럼 빈틈이 잇달아도 긴 말에 곧바로 답한다.
    """
    courses = [course for course in courses if any(map(str.isalnum, course.title))]
    return [
        (course, re.compile(LEAD + gap.join(spell(course.title)), re.IGNORECASE))  # 'UP 코스'를 'up 코스'라고 적어도 된다
        for spell, gap in ((_written, r"\s*+"), (_heard, r"[\W_]*+"))
        for course in sorted(courses, key=lambda course: -len(spell(course.title)))
    ]


def _written(title: str) -> list[str]:
    """적힌 그대로 맞춰 볼 글자들. 띄어쓰기만 보지 않는다."""
    return [re.escape(letter) for letter in title if not letter.isspace()]


def _heard(title: str) -> list[str]:
    """소리 나는 대로 맞춰 볼 글자들. 쉼표 같은 부호는 마이크로 들리지 않으니 보지 않고, +는 '플러스'나 '과'로 읽어도 맞는다."""
    return [PLUS if letter == "+" else re.escape(letter) for letter in title if letter.isalnum() or letter == "+"]


def _named(order: str, names: Names) -> tuple[Course | None, bool]:
    """이름으로 부른 코스와, 돌리라는 말인지. 이름으로 부른 말이 아니면 (None, False)."""
    for course, name in names:
        if (match := name.match(order)) and (said := PICK.fullmatch(_plain(order[match.end() :]))):
            if not course.mine and not any(said.groups()):  # 기본 코스는 "탈수", "탈수해"만으로는 무엇을 하라는 말인지 모른다
                break  # 이름이 같은 내 기능을 대신 고르지도 않는다
            return course, said["verb"] in BEGIN
    return None, False


# 하기 ---------------------------------------------------------------------


def _press(machine: Machine, name: str, minute: int | None) -> tuple[str, bool]:
    if name in ("on", "off"):
        if machine.power == (name == "on"):
            return ("이미 켜져 있어요." if machine.power else "이미 꺼져 있어요."), True
        return machine.press("power", minute) or ("전원을 켰어요." if machine.power else "전원을 껐어요."), True
    if name in ("open", "close"):
        if machine.door_open == (name == "open"):
            return ("문이 이미 열려 있어요." if machine.door_open else "문이 이미 닫혀 있어요."), True
        said = machine.press("door", minute)
        return said or ("문을 열었어요." if machine.door_open else "문을 닫았어요."), machine.door_open == (name == "open")
    playing = machine.run is not None and machine.run.playing
    if name == "stop":
        if not playing:
            return "지금은 돌고 있지 않아요.", True
        return machine.press("start", minute) or "멈췄어요. 이어서 하려면 '계속해 줘'라고 말해 주세요.", not machine.run.playing
    if playing:
        return "이미 돌고 있어요.", True
    held = machine.busy()  # 돌지 않는데 하던 일이 있으면 멈춰 둔 것이다. 그때는 새로 시작하는 것이 아니라 이어서 한다
    if not machine.power:
        machine.press("power")
    if said := machine.press("start", minute):
        return said, False
    title = josa(f"'{machine.run.title}'", "을/를")
    return (f"{title} 이어서 돌려요." if held else f"{title} 시작했어요."), True


def _tell(machine: Machine, words: str, minute: int | None) -> tuple[str, bool]:
    """아무것도 하지 않고 고객에게 할 말만 보탠다."""
    return words, True


def _undo(machine: Machine, seen: int | None, minute: int | None = None) -> tuple[str, bool]:
    """마지막으로 넣은 기능을 뺀다. 고객이 보던 모습(seen)과 지금이 다르면 본체가 거절한다."""
    shown = machine.update
    return machine.undo(seen), machine.update is not shown  # 되돌렸으면 표시창에 새 업데이트가 뜬다


def _set(machine: Machine, name: str, value: int, course: Course | None = None, minute: int | None = None) -> tuple[str, bool]:
    """값 하나를 맞춘다. course는 같은 말 안에서 곧 고를 코스다. 값은 그 코스가 쓸 것이므로 그 코스의 버튼에 묻는다.

    하던 일이 있으면 맞출 수 없으므로 시각은 쓰지 않는다.
    """
    low, high = LIMITS[name]
    if not low <= value <= high:
        return f"{low}에서 {high} 사이로만 맞출 수 있어요. 이 한계는 안전 때문에 바꿀 수 없어요. 다시 말해 주세요.", False
    # 그 버튼을 눌렀다면 들었을 말. 본체는 그대로 둔 채 똑같은 것을 하나 더 만들어, 값을 쓸 코스에 놓고 눌러 본다.
    # 그 코스가 내 기능이거나, 그 값을 쓰지 않거나, 하던 일이 있으면 버튼이 까닭을 말한다
    there = replace(machine, power=True, course=course.id if course else machine.course)
    if there.chosen().mine:  # 내 기능에는 이번 한 번만 쓸 값을 본체에서 맞춘다. 버튼처럼 한 칸씩 넘기지 않고 말한 값으로 바로 맞춘다
        if trouble := there.by_hand(name, value):
            return trouble, False
        machine.power = True
        machine.choose(there.chosen().id)
        machine.by_hand(name, value)
        return machine.said_by_hand(name), True
    if trouble := there.press(name):
        return trouble, False
    course = there.chosen()
    if name == "spin" and value > course.top_spin:  # 맞춰도 이 코스는 그만큼 돌리지 않는다. 맞췄다고 하면 거짓말이 된다
        asked = josa(str(value), "으로/로")
        return f"'{course.title}' 코스는 탈수를 {course.top_spin}까지만 해서 {asked} 맞출 수 없어요. 더 세게 하려면 다른 코스를 골라 주세요.", False
    machine.power = True
    setattr(machine, name, value)
    machine.choose(machine.course)
    what = {"temp": f"온도를 {value}도로", "rinse": f"헹굼을 {value}번으로", "spin": f"탈수를 {josa(str(value), '으로/로')}"}[name]
    return f"{what} 맞췄어요.", True


def _choose(machine: Machine, course: Course, begin: bool, minute: int | None) -> tuple[str, bool]:
    title = f"'{course.title}'"
    if course not in machine.courses():  # 알아들을 때는 있었는데 앞의 말로 되돌려서 없어졌다
        return f"{josa(title, '은/는')} 이제 세탁기에 없어요. 다른 코스를 말해 주세요.", False
    if machine.busy():
        if begin and course.id == machine.course:  # 하던 바로 그 코스를 돌리라는 말이다. 바꾸는 일이 아니니 시작이라고 한 것과 같다
            return _press(machine, "go", minute)
        return machine.cannot("바꿀"), False
    machine.power = True
    machine.choose(course.id)
    return _press(machine, "go", minute) if begin else (f"{josa(title, '을/를')} 골랐어요.", True)
