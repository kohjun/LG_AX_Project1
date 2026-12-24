"""시험 보기. AI에게 시험지를 풀게 하고 답을 저장한 뒤 채점한다.

  uv run -m evals.answer                         # 연습 채점 한 번 (K-EXAONE)
  uv run -m evals.answer --model claude-opus-5-6 # Claude로
  uv run -m evals.answer --once                  # 한 번 더 살피기를 끄고. 켰을 때와 점수를 견준다
  uv run -m evals.answer washer_exam --times 3   # 본 채점. BUILD가 끝날 때만. 하루 횟수가 모자라면 여러 날에 나눠 본다
  uv run -m evals.answer --restart               # 받아 둔 답을 지우고 처음부터

되물으면 시험지에 정해 둔 고객의 대답을 들려준다. 시험지의 정답 장면은 AI에게 보여 주지 않는다.

답은 하나 받을 때마다 evals/replies/unfinished/에 적어 둔다. 하루 횟수를 다 쓰거나 연결이 끊기거나 Ctrl+C로 멈춰도
받은 답은 남고, 같은 명령을 다시 실행하면 답이 없는 문제만 묻는다. 답을 모두 받아야 채점하고 evals/replies/에 답 파일을 쓴다.
--restart를 붙여 시작한 시험이 멈췄으면 다음에는 --restart를 빼고 실행한다. 그대로 두면 받은 답을 또 지우고 처음부터 본다.
AI가 문제를 제대로 풀면 본 채점 세 번은 한 번도 틀리지 않고 가장 적게 불러도 180번을 부른다. 그러면 K-EXAONE의
기본 한도(하루 100번)로는 하루에 끝낼 수 없어 여러 날에 나눠 본다.

Ctrl+C를 누르면 새 문제는 묻지 않고, 묻고 있던 문제는 답이 오면 적어 둔 뒤에 끝난다. 그 답을 기다리느라 시간이 걸릴 수 있다.

받아 둔 답은 시험지, AI 이름, --once, --times가 모두 같은 명령만 이어 쓴다. 답을 받은 뒤에 시험지를 고쳤으면
AI를 부르지 않고 멈춘다. 그때는 --restart로 처음부터 본다. 받아 둔 답은 시험을 마쳤을 때와 --restart를 주었을 때만 지운다.
지시문(maker/guide.py)이나 코드를 고친 것은 알아채지 못한다. 고쳤으면 --restart로 처음부터 봐야 옛 답과 섞이지 않는다.

받아 둔 파일을 다른 프로그램이 오래 잡고 있거나 디스크에 쓸 수 없으면, 답이 어디까지 적혀 있는지 알리고 멈춘다.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import math
import os
import re
import sys
import threading
import time
from collections import Counter
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import TypeVar

from evals.score import HERE, read_exam, report, score
from maker.make import MAX_ASKS, Talk, make
from maker.model import DEFAULT, Busy, Declined, Model, NoAnswer, Offline, SignInNeeded, named

AS_SAID = "처음에 말한 그대로 해 줘."  # 대답이 정해져 있지 않은 요청에 되물었을 때
TOGETHER = 5  # 한꺼번에 묻는 문제 수. AI가 together로 따로 정해 두었으면 그 수를 따른다

Result = TypeVar("Result")


def answer(model: Model, question: dict, look_twice: bool = True) -> dict:
    """문제 하나를 풀고 채점표가 읽는 모양의 답을 낸다."""
    talk = Talk(question["text"])
    asks: list[dict] = []
    looks: list[dict] = []
    try:
        made = make(model, talk, look_twice=look_twice)
        while made.status == "되묻는 중" and len(talk.turns) < MAX_ASKS:
            asks += [ask.model_dump() for ask in made.design.asks]
            said = question.get("answer", AS_SAID) if not talk.turns else AS_SAID
            talk.turns.append(("\n".join(ask.question for ask in made.design.asks), said))
            looks += map(asdict, made.looks)
            made = make(model, talk, look_twice=look_twice)
    except NoAnswer as error:
        return {"lane": "못 만듦", "asks": asks, "code": "", "why": f"AI의 답을 받지 못함: {error}", "tries": 0}
    return {
        "lane": "되묻기" if asks else "만들기" if made.code else "못 만듦",
        "asks": asks,
        "code": made.code,
        "why": made.why,
        "looks": looks + [asdict(look) for look in made.looks],
        "tries": len(made.tries),
        "log": [{"code": old.code, "problems": old.problems, "changed": old.changed} for old in made.tries],
    }


def sit(
    model: Model, exam: dict, times: int, look_twice: bool = True, runs: list[dict] | None = None, keep: Callable[[], None] = lambda: None
) -> list[dict]:
    """시험을 times번 본다. 문제끼리는 서로 모르게 따로 묻는다.

    runs에 받아 둔 답이 있으면 그 문제는 다시 묻지 않는다. 답을 하나 받을 때마다 runs에 적고 keep을 부른다.
    끝까지 보지 못하고 오류로 끝나도 그때까지 받은 답은 runs에 남아 있다.
    """
    runs = [{} for _ in range(times)] if runs is None else runs
    todo = [(run, question) for run in runs for question in exam["questions"] if question["id"] not in run]
    lock, stop = threading.Lock(), threading.Event()

    def work(run: dict, question: dict) -> None:
        if stop.is_set():
            return
        try:
            reply = answer(model, question, look_twice)
            with lock:
                run[question["id"]] = reply
                keep()
        except BaseException:  # 한 문제가 막히면 새 문제는 묻지 않는다. 함께 묻고 있던 문제의 답은 마저 받아 적는다
            stop.set()
            raise

    with ThreadPoolExecutor(getattr(model, "together", TOGETHER)) as pool:
        try:
            jobs = [pool.submit(work, *job) for job in todo]
            while wait(jobs, timeout=0.5).not_done:  # 끝없이 기다리면 Windows에서는 Ctrl+C가 닿지 않는다
                pass
        except KeyboardInterrupt:
            stop.set()
            print("멈춥니다. 지금까지 받은 답은 이미 적어 두었고, 묻고 있는 문제는 답이 오면 적어 두고 끝나므로 그 답을 기다리느라 시간이 걸릴 수 있습니다.", flush=True)
            raise
    for job in jobs:
        job.result()  # 막힌 문제가 있었으면 그 오류가 여기서 난다
    return [{question["id"]: run[question["id"]] for question in exam["questions"]} for run in runs]


class NotKept(Exception):
    """받은 답을 파일에 적어 두지 못했다."""


class Others(ValueError):
    """받아 둔 파일에 다른 설정으로 받은 답이 들어 있다. 읽을 수 있는 답이라 지우라고 권하지 않는다."""


SETTINGS = {"exam": "시험지", "made_by": "AI 이름", "look_twice": "--once", "times": "--times"}  # 받아 둔 답이 누구 것인지 가르는 것
CLOSE = "다른 프로그램이 이 파일을 열고 있다면 닫은 뒤에 같은 명령을 다시 실행해 주세요."


def kept(path: Path, head: dict) -> tuple[list[dict], list | None]:
    """받아 둔 답과 앞서 막혔던 자리를 읽는다. 없으면 빈 답. 이 시험의 답으로 쓸 수 없으면 ValueError로 까닭을 알린다."""
    if not path.exists():
        return [{} for _ in range(head["times"])], None
    try:
        saved = json.loads(_patiently(lambda: path.read_text(encoding="utf-8-sig")))  # 메모장으로 저장한 파일은 맨 앞에 BOM이 붙는다
        runs, stuck = saved.pop("so_far"), saved.pop("stuck", None)
        if saved == head and [type(run) for run in runs] == [dict] * head["times"]:
            return runs, stuck
    except (ValueError, LookupError, TypeError, AttributeError):
        raise ValueError("파일을 읽지 못했습니다.") from None
    if saved.get("print") not in (None, head["print"]):
        raise ValueError("답을 받은 뒤에 시험지가 바뀌었습니다.")
    if saved.keys() == head.keys() and saved != head:
        other = ", ".join(label for key, label in SETTINGS.items() if saved[key] != head[key])
        raise Others(f"이 파일에는 다른 설정으로 받은 답이 들어 있습니다(다른 것: {other}).")
    raise ValueError("파일을 읽지 못했습니다.")


def cut_short(error: BaseException, before: int, done: int, total: int, path: Path, restarted: bool = False, again: str = "") -> str:
    """끝까지 보지 못했을 때 알리는 글. 답을 얼마나 받았는지, 왜 멈췄는지, 다음에 무엇을 하면 되는지.

    restarted는 --restart로 시작한 실행인가. again은 앞서도 같은 까닭으로 막혔던 문제.
    """
    why = "Ctrl+C로 멈췄습니다." if isinstance(error, KeyboardInterrupt) else str(error)
    new, left = done - before, total - done
    lines = [f"시험을 마치기 전에 멈춰서 채점하지 않았습니다. 받아야 할 답 {total}개 가운데 {done}개를 받았습니다.", f"멈춘 까닭: {why}"]
    if again:  # 같은 명령을 다시 실행하라는 말만 되풀이하지 않는다
        lines.append(f"앞서도 같은 문제({again})에서 같은 까닭으로 멈췄습니다. AI가 이 문제를 계속 받지 않으면 다시 실행해도 여기서 멈춥니다.")
        lines.append("답을 모두 받아야 채점하므로 이 문제를 빼고 채점할 수는 없습니다.")
    if done:
        rest = f"받은 답은 다시 묻지 않고 남은 {left}개만 묻습니다" if left else "AI에게 더 묻지 않고 바로 채점합니다"
        lines += [f"받은 답을 적어 둔 곳: {path}", f"{_again(restarted)} {rest}."]
        if restarted:  # 같은 명령에는 --restart가 들어 있어, 그대로 실행하면 이어 보지 않는다
            lines.append("--restart를 그대로 두면 받은 답을 지우고 처음부터 다시 봅니다.")
    else:
        lines.append("받은 답이 없어 적어 둔 것도 없습니다. 같은 명령을 다시 실행하면 처음부터 봅니다.")
    if isinstance(error, Busy) and error.today:  # 내일이면 끝난다고 말하지 않는다. 받은 수로 어림한 날수만 알린다
        pace = "이번에는 하나도 받지 못해 며칠이 걸릴지 알 수 없습니다."
        if new:
            pace = f"이번에 {new}개를 받았으니 같은 속도면 {math.ceil(left / new)}일 더 걸립니다."
        lines.append(f"하루에 쓸 수 있는 횟수가 정해져 있어 여러 날에 나눠 봐야 합니다. {pace}")
    return "\n".join(lines)


def not_kept(why: str, saved: int, lost: int, total: int, path: Path, restarted: bool = False) -> str:
    """받은 답을 적어 두지 못해 멈췄을 때 알리는 글. 답이 어디까지 적혀 있는지, 다음에 무엇을 하면 되는지."""
    lines = [f"받은 답을 파일에 적어 두지 못해 멈췄습니다({why}). 채점하지 않았습니다."]
    missed = f" 그 뒤에 받은 {lost}개는 적지 못했습니다." if lost else ""
    if saved:
        lines.append(f"받아야 할 답 {total}개 가운데 {saved}개가 적혀 있습니다.{missed}")
        after = f"{_again(restarted)} 적혀 있는 답은 다시 묻지 않고 남은 {total - saved}개만 묻습니다."
    else:
        lines.append(f"적혀 있는 답이 없습니다.{missed}")
        after = "같은 명령을 다시 실행하면 처음부터 봅니다."
    lines.append(f"적어 두는 곳: {path}")
    lines.append(f"다른 프로그램이 이 파일을 열고 있다면 닫고, 디스크에 빈 자리가 있는지 확인해 주세요. 그런 뒤에 {after}")
    return "\n".join(lines)


def _again(restarted: bool) -> str:
    """이어 보려면 무엇을 실행하나. --restart로 시작했다면 같은 명령은 받은 답을 지운다."""
    return "--restart를 빼고 같은 명령을 다시 실행하면" if restarted else "같은 명령을 다시 실행하면"


def _stuck(exam: dict, runs: list[dict], error: BaseException) -> list | None:
    """AI가 받지 않아 막힌 자리. 몇 번째 보기의 어느 문제에서 무슨 말을 들었나.

    한 문제가 막히면 그 앞의 문제는 답을 다 받고 끝나므로, 답이 없는 첫 문제가 막힌 문제다.
    """
    if not isinstance(error, Declined):
        return None
    left = ([sitting, question["id"]] for sitting, run in enumerate(runs, 1) for question in exam["questions"] if question["id"] not in run)
    where = next(left, None)
    return where and [*where, str(error)]


def _answers(path: Path) -> int | None:
    """받아 둔 파일에 든 답의 수. 읽을 수 없으면 None."""
    try:
        return sum(len(run.keys()) for run in json.loads(path.read_text(encoding="utf-8-sig"))["so_far"])
    except (OSError, ValueError, LookupError, TypeError, AttributeError):
        return None


def _already(folder: Path, content: dict) -> Path | None:
    """같은 답을 담은 답 파일이 이미 있으면 그 파일. 답 파일을 쓰고도 받아 둔 파일을 지우지 못한 뒤에 같은 파일을 또 쓰지 않으려고 본다."""
    for path in sorted(folder.glob("*.json")):
        try:
            if json.loads(path.read_text(encoding="utf-8-sig")) == content:
                return path
        except (OSError, ValueError):
            pass
    return None


def _said(error: OSError) -> str:
    """파일을 다루지 못했을 때 컴퓨터가 알린 까닭."""
    return error.strerror or str(error)


def _write(path: Path, content: dict) -> None:
    """쓰다 끊겨도 반쯤 쓴 파일이 남지 않게, 옆에 다 쓴 뒤에 이름을 바꾼다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + ".tmp")
    try:
        with open(temp, "w", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(content, ensure_ascii=False, indent=1))
            file.flush()
            os.fsync(file.fileno())  # 이름을 바꾼 뒤에 전원이 나가도 속이 빈 파일이 되지 않게
        _patiently(lambda: os.replace(temp, path))
    except OSError:  # 쓰지 못했으면 옆에 쓰던 것을 남기지 않는다
        with contextlib.suppress(OSError):
            temp.unlink(missing_ok=True)
        raise


def _patiently(act: Callable[[], Result]) -> Result:
    """파일을 읽거나 바꾸거나 지운다. Windows에서는 다른 프로그램이 그 파일을 열고 있는 동안 거절되므로, 잠깐씩 쉬며 몇 번 더 해 본다."""
    for _ in range(3):
        try:
            return act()
        except PermissionError:
            time.sleep(0.5)
    return act()  # 끝내 안 되면 그 오류로 멈춘다. 먼저 적어 둔 답은 그대로 남아 있다


def _safe(name: str) -> str:
    """파일 이름으로 쓸 수 있게 한다. AI 이름에는 :이나 /가 들어 있을 수 있다."""
    return re.sub(r"[^\w.-]", "_", name)


def _own(name: str) -> str:
    """AI 이름마다 다른 파일 이름을 낸다. 글자를 바꾸거나 대소문자만 다른 이름은 한 파일로 모일 수 있어(exa:one과 exa/one) 이름의 지문을 붙인다."""
    safe = _safe(name)
    return safe if safe == name == name.lower() else f"{safe}-{hashlib.sha256(name.encode()).hexdigest()[:8]}"


def main() -> int:
    options = argparse.ArgumentParser(prog="uv run -m evals.answer", description="AI에게 시험을 보게 한다")
    options.add_argument("exam", nargs="?", default="washer_practice", choices=["washer_practice", "washer_exam"])
    options.add_argument("--times", type=int, default=1, help="같은 시험을 몇 번 볼까")
    options.add_argument("--once", action="store_true", help="한 번 더 살피기를 끈다")
    options.add_argument("--model", default=DEFAULT, help=f"쓸 AI. claude로 시작하면 Claude, 아니면 K-EXAONE (기본 {DEFAULT})")
    options.add_argument("--restart", action="store_true", help="받아 둔 답을 지우고 처음부터 본다")
    given = options.parse_args()
    exam, model = read_exam(given.exam), named(given.model)
    head = {"exam": given.exam, "print": exam["print"], "made_by": given.model, "look_twice": not given.once}
    total = len(exam["questions"]) * given.times
    # 끝까지 보지 못한 시험의 답을 두는 곳. 시험지, AI, 살피기, 보는 횟수가 모두 같은 명령만 이 답을 이어 쓴다
    mine = {**head, "times": given.times}
    unfinished = HERE / "replies" / "unfinished" / f"{given.exam}_{_own(given.model)}_x{given.times}{'_once' if given.once else ''}.json"
    if given.restart and unfinished.exists():
        had = _answers(unfinished)
        try:
            _patiently(lambda: unfinished.unlink(missing_ok=True))
        except OSError as error:
            still = "받아 둔 답도" if had is None else f"받아 둔 답 {had}개도"
            print(f"받아 둔 답을 지우지 못해 시험을 시작하지 않았습니다({_said(error)}). AI를 부르지 않았고 {still} 그대로 있습니다.")
            print(f"받아 둔 곳: {unfinished}\n{CLOSE}")
            return 1
        print("읽을 수 없던 받아 둔 파일을 지우고 처음부터 봅니다.\n" if had is None else f"받아 둔 답 {had}개를 지우고 처음부터 봅니다.\n")
    try:
        so_far, stuck_before = kept(unfinished, mine)
    except OSError as error:  # 읽을 수 없을 뿐 답은 멀쩡할 수 있다. 지우라고 권하지 않는다
        print(f"받아 둔 답을 읽지 못해 시험을 시작하지 않았습니다({_said(error)}). AI를 부르지 않았고 이 파일도 그대로 두었습니다.")
        print(f"받아 둔 곳: {unfinished}\n{CLOSE}")
        return 1
    except ValueError as error:
        print(f"받아 둔 답을 이어 쓸 수 없습니다. {error}\n받아 둔 곳: {unfinished}")
        if isinstance(error, Others):
            print("AI를 부르지 않았고 이 파일도 그대로 두었습니다. 읽을 수 있는 답이니 누구의 답인지 먼저 확인해 주세요.")
            print("이 파일을 다른 곳으로 옮기거나 직접 지운 뒤에 같은 명령을 다시 실행하면 처음부터 봅니다.")
        else:
            print("AI를 부르지 않았고 이 파일도 그대로 두었습니다. --restart를 붙여 실행하면 이 파일을 지우고 처음부터 봅니다.")
        return 1
    before = saved = sum(map(len, so_far))  # saved는 파일에 적혀 있는 답의 수
    if before:
        rest = f"남은 {total - before}개만 AI에게 묻습니다" if before < total else "AI에게 더 묻지 않고 바로 채점합니다"
        print(f"받아 둔 답 {before}개에 이어서 봅니다. {rest}. 그동안 지시문이나 코드를 고쳤다면 --restart를 붙여 처음부터 보세요.\n")

    def keep() -> None:
        nonlocal saved
        try:
            _write(unfinished, {**mine, "so_far": so_far})
        except OSError as error:
            raise NotKept(_said(error)) from error
        saved = sum(map(len, so_far))

    try:
        runs = sit(model, exam, given.times, not given.once, so_far, keep)
    except NotKept as error:  # 적어 두지 못한 답은 다음에 이어 볼 수 없다. 더 묻지 않고 멈춘다
        print(not_kept(str(error), saved, sum(map(len, so_far)) - saved, total, unfinished, given.restart))
        return 1
    except (SignInNeeded, Busy, Offline, Declined, KeyboardInterrupt) as error:  # 시험을 끝까지 보지 못하면 점수를 내지 않는다
        stuck = _stuck(exam, so_far, error)
        if stuck and any(so_far):  # 다음에 같은 문제에서 또 막히면 알아볼 수 있게 막힌 자리를 적어 둔다. 받은 답이 없으면 파일도 없다
            with contextlib.suppress(OSError):
                _write(unfinished, {**mine, "so_far": so_far, "stuck": stuck})
                saved = sum(map(len, so_far))
        again = ""
        if stuck and stuck == stuck_before:
            again = stuck[1] if given.times == 1 else f"{stuck[0]}번째 보기의 {stuck[1]}"
        print(cut_short(error, before, saved, total, unfinished, given.restart, again))
        return 1
    content = {**head, "runs": runs}
    path = _already(HERE / "replies", content) if 0 < total == before else None  # 새로 받은 답이 없을 때만 본다
    written = path is None
    if written:
        path = HERE / "replies" / _safe(f"{given.exam}_{given.model}_{datetime.now():%Y%m%d_%H%M%S}.json")
        try:
            _write(path, content)
        except OSError as error:
            print(f"답은 모두 받았지만 답 파일을 쓰지 못해 채점하지 않았습니다({_said(error)}).\n쓰려던 곳: {path}")
            print(f"받은 답 {total}개는 받아 둔 곳에 그대로 있습니다: {unfinished}")
            print(f"디스크에 빈 자리가 있는지 확인한 뒤에 {_again(given.restart)} AI에게 더 묻지 않고 바로 채점합니다.")
            return 1
    try:
        _patiently(lambda: unfinished.unlink(missing_ok=True))
        stays = ""
    except OSError as error:  # 답 파일은 이미 썼다. 점수는 내고, 받아 둔 파일이 남았다고 알린다
        stays = _said(error)
    print(report(score(exam, runs)))
    tries = Counter(reply["tries"] for run in runs for reply in run.values() if reply["code"])
    print("\n코드를 쓴 횟수: " + ", ".join(f"{count}번 만에 {number}개" for count, number in sorted(tries.items())))
    print(f"쓴 토큰{'(이번 실행에서만)' if before else ''}: " + ", ".join(f"{name} {count:,}" for name, count in model.tokens.items()))
    print(f"답을 저장한 곳: {path}")
    if not written:
        print("같은 답이 이미 이 파일에 저장되어 있어 새로 쓰지 않았습니다.")
    if stays:
        print(f"\n받아 둔 파일을 지우지 못했습니다({stays}): {unfinished}")
        print("채점은 끝났고 답 파일도 위에 적힌 곳에 있습니다. 이 파일은 직접 지워 주세요.")
        print(f"지우지 않고 {_again(given.restart)} AI에게 묻지 않고 같은 채점을 한 번 더 보여 준 뒤에 이 파일을 지웁니다. 답 파일은 이미 있으므로 새로 쓰지 않습니다.")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
