"""하루에 한 번 하는 일. 쓴 기록에서 고칠 때를 찾아 고친 버전을 만들어 두고, 고객에게 꺼낼 제안 하나를 장부에 적는다(계획서 5절).

  uv run -m maker.daily           지금 한 번 살펴본다
  uv run -m maker.daily --wait    켜 두는 일꾼. n8n이 하루에 한 번 부르면 그때 살펴본다

세탁기에는 아무것도 넣지 않는다. 넣을지는 고객이 휴대폰에서 정한다. 화면은 장부에서 기다리는 제안을 읽어 보여 줄 뿐이다.
고친 버전을 만드는 데는 몇 분이 걸린다. 그래서 고객이 기다리는 자리가 아니라 뒤에서 미리 만들어 둔다.
기능을 뺀 까닭을 묻는 제안만은 물음만 적어 두고, 고객의 대답을 들은 화면이 그 자리에서 만든다(build).

n8n은 컨테이너 안에 있어 이 프로그램을 직접 돌리지 못한다. 그래서 둘은 데이터베이스의 표(looks)에서만 만난다.
n8n은 살펴보라는 줄을 넣기만 하고, 일꾼(serve)은 그 줄을 가져가 살펴본 뒤 결과를 적는다. 서로를 모른다.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from core.package import save
from core.setup import Refused, read_past, read_setup
from maker.improve import Old, Proposal, Unfixable, fix, improve, question
from maker.model import Model, connected
from watch.events import Event
from watch.signals import UNDONE, Signal, find
from watch.suggest import Suggestion, pick, raised, words

ROOT = Path(__file__).resolve().parent.parent
USED = "사용 기록"  # 요청이 온 곳. 고객이 시킨 것이 아니라 쓰는 모습을 보고 에이전트가 먼저 꺼냈다(store.journal의 USED와 같은 말)
TOO_LONG = "고객의 말에 고친 까닭을 덧붙이니 꾸러미에 적을 수 있는 길이를 넘음"
# 살펴본 결과를 부름에 적는 말(looks.outcome). 표가 받는 말과 같아야 한다
NOTHING, OFFERED, ASKED, UNMADE, BROKE = "꺼낼 것 없음", "제안함", "까닭을 물음", "못 만듦", "실패"
EVERY = 30  # 일꾼이 부름이 왔는지 보는 간격(초)


@dataclass(frozen=True)
class Built:
    """신호 하나로 만들어 본 것."""

    proposal: Proposal
    folder: Path | None = None  # 저장한 꾸러미. 만들지 못했으면 None
    request: str | None = None  # 기록이 이 일에 붙인 번호

    @property
    def version(self) -> int | None:
        return int(self.folder.name.removeprefix("v")) if self.folder else None

    def suggestion(self, now: datetime) -> Suggestion:
        """장부에 적을 제안. 만들지 못했으면 닫힌 채로 적힌다."""
        return replace(self.proposal.suggestion(now, self.version), request=self.request)


def look(
    model: Model,
    home: Path,
    made: Path,
    usage,
    ledger,
    journal,
    *,
    book=None,
    now: datetime | None = None,
    tell: Callable[[str], None] = lambda status: None,
) -> Suggestion | None:
    """기록을 살펴 제안 하나를 장부에 적고 그것을 돌려준다. 꺼낼 것이 없으면 None.

    home은 세탁기 폴더, made는 만든 꾸러미를 두는 폴더, usage와 ledger는 사용 기록과 제안 장부(store), journal은 요청의 기록이다.
    만들지 못한 것도 닫힌 채로 적어 돌려준다. 날마다 같은 일로 AI를 부르지 않으려는 것이다.
    사용 기록이나 장부를 읽지 못하면 그 오류(Unread)가 그대로 올라간다. 빈 것으로 여기면 거절한 제안을 또 꺼내게 된다.
    AI가 답하지 못해도 오류가 그대로 올라가고 장부에는 적지 않는다. 다음에 다시 해 본다.
    """
    events, past = usage.read(), ledger.read()
    now = max([now or datetime.now(), *(event.when for event in events)])  # 세탁기의 달력은 하룻밤을 건너뛸 때마다 앞서간다
    signal = pick(find(events, now), past, now)
    old = kept(home, signal.feature, signal.version, book=book, past=signal.kind == UNDONE) if signal else None
    if old is None:
        return None
    if signal.kind == UNDONE:  # 무엇을 고칠지 모른다. 까닭부터 묻는다
        return ledger.add(raised(signal, now, question(signal, old)))
    return ledger.add(build(model, signal, old, events, now, made, journal, tell=tell).suggestion(now))


def build(
    model: Model,
    signal: Signal,
    old: Old,
    events: Sequence[Event],
    now: datetime,
    made: Path,
    journal,
    answer: str = "",
    tell: Callable[[str], None] = lambda status: None,
) -> Built:
    """신호 하나로 고친 버전을 만들어 꾸러미로 저장한다. 세탁기에는 넣지 않는다.

    이 일은 기록(journal)에 '사용 기록'에서 온 요청으로 남는다. 고쳐 달라고 할 수 없는 신호(한계 밖의 값)는 AI를 부르지 않고 요청으로도 적지 않는다.
    """
    try:
        fix(signal, old, events, now, answer)
    except Unfixable as error:
        return Built(Proposal(signal, old, why=str(error)))
    request = journal.open(" ".join(filter(None, [words(signal, old.title), answer])), source=USED)
    told: list[str] = []

    def step(status: str) -> None:
        told.append(status)
        tell(status)
        journal.mark(request, status)

    try:
        improved = improve(model, signal, old, events, now, answer, tell=step)
    except Exception:
        journal.end(request, "AI가 답하지 못함")
        raise
    result = improved.made
    journal.fill(request, lane=result.design.lane)
    if improved.ok:
        try:
            folder = save(made, old.id, old.title, result.code, result.scenes, improved.made_from, improves=old.version)
        except ValueError:
            result = replace(result, why=TOO_LONG)
        else:
            version = int(folder.name.removeprefix("v"))
            journal.pack(request, old.id, version, old.title, result.code, list(result.scenes), improves=old.version)
            journal.mark(request, "승인 대기", title=old.title, feature=old.id, version=version)
            return Built(Proposal(signal, old, improved), folder, request)
    why = result.why or "고친 버전을 만들지 못함"
    journal.fill(request, why=why)
    if told[-1:] != ["못 만듦"]:
        step("못 만듦")
    return Built(Proposal(signal, old, improved, why), request=request)


def kept(home: Path, feature: str, version: int, *, book=None, past: bool = False) -> Old | None:
    """세탁기가 가진 그 기능의 그 버전. 없거나 읽을 수 없으면 None.

    past가 꺼져 있으면 지금 들어 있는 것만 준다. 그사이 다른 버전으로 바뀌었거나 뺀 기능은 고치지 않는다. 켜면 넣었던 적이 있는 것까지 찾는다(되돌린 기능).
    """
    try:
        if not past and getattr(read_setup(home, book=book).get(feature), "version", None) != version:
            return None
        found, code, scenes = read_past(home, feature, version, book=book)
    except Refused:
        return None
    return Old(found.id, found.version, found.title, found.made_from, code, tuple(scenes))


def told(found: Suggestion | None) -> tuple[str, str]:
    """살펴본 결과를 부름에 적을 말로. (결과, 무엇에 관한 것인가)"""
    if found is None:
        return NOTHING, ""
    about = f"{found.feature} v{found.version}, {found.kind}"
    if found.closed:
        return UNMADE, about
    return (OFFERED, f"{about} → v{found.new}") if found.new else (ASKED, about)


def serve(
    calls,
    once: Callable[[], Suggestion | None],
    *,
    every: float = EVERY,
    rest: Callable[[float], None] = time.sleep,
    say: Callable[[str], None] = print,
    rounds: int | None = None,
) -> None:
    """부름을 기다렸다가 올 때마다 한 번 살펴보고(once) 결과를 적는다. 켜 두는 일꾼이다.

    calls는 살펴보라는 부름(store.looks)이다. rounds를 주면 그만큼만 보고 돌아온다(시험용). 주지 않으면 멈출 때까지 돈다.
    살펴보다가 틀어져도(AI가 답하지 못함, 데이터베이스가 꺼짐) 멈추지 않는다. 그 부름에 '실패'와 까닭을 적고 다음 부름을 기다린다.
    부름을 읽지 못하는 동안에는 같은 말을 되풀이하지 않고 처음 한 번만 알린다.
    """
    deaf, count = False, 0
    while rounds is None or count < rounds:
        count += 1
        try:
            call = calls.take()
        except Exception as error:  # 일꾼은 멈추지 않는다. 다음에 다시 본다
            if not deaf:
                say(f"부름을 읽지 못했습니다. 읽힐 때까지 {every:g}초마다 다시 봅니다. ({_brief(error)})")
            deaf, call = True, None
        else:
            if deaf:
                say("부름이 다시 읽힙니다.")
            deaf = False
        if call is None:
            rest(every)
            continue
        say(f"{call.id}번 부름({call.by})을 받아 살펴봅니다.")
        try:
            outcome, note = told(once())
        except Exception as error:
            outcome, note = BROKE, _brief(error)
        say(f"  {outcome}" + (f": {note}" if note else ""))
        try:
            calls.done(call.id, outcome, note)
        except Exception as error:  # 결과를 적지 못한 부름은 한 시간 뒤에 '살펴보다가 멈춤'으로 닫힌다
            say(f"  결과를 적지 못했습니다. ({_brief(error)})")


def _brief(error: Exception) -> str:
    return " ".join(f"{type(error).__name__}: {error}".split())[:300]


def main(argv: Sequence[str] | None = None) -> int:
    """이 컴퓨터의 세탁기 하나를 살펴본다. 화면(app.py)과 같은 폴더와 데이터베이스를 쓴다. --wait를 주면 n8n이 부를 때마다 살펴본다."""
    from store import installs, looks, suggestions, usage  # 여기서만 데이터베이스를 안다. 위의 함수들은 받은 것만 쓴다
    from store.journal import connected as journal

    given = list(sys.argv[1:] if argv is None else argv)
    if set(given) - {"--wait"}:
        print("쓰는 법: uv run -m maker.daily [--wait]")
        return 2
    model = connected()
    if model is None:
        print("AI가 연결되지 않아 살펴보지 않았습니다. 고친 버전은 AI가 써야 합니다.")
        return 1
    folder = Path(os.environ.get("UP_HOME") or ROOT / "home")
    washer = folder / "washer"

    def once() -> Suggestion | None:
        # 살펴볼 때마다 새로 잇고 끝나면 닫는다. 일꾼은 며칠씩 켜 두므로, 이어 둔 채 두면 그사이 데이터베이스를 다시 켰을 때 그날 몫이 실패한다
        used, ledger, noted, book = usage.connected(washer), suggestions.connected(washer), journal(), installs.connected(washer)
        try:
            return look(model, washer, folder / "made", used, ledger, noted, book=book, tell=lambda status: print(f"  {status}", flush=True))
        finally:
            for shut in (getattr(used, "close", None), getattr(ledger, "shut", None), getattr(noted, "shut", None), getattr(book, "close", None)):
                if shut is not None:
                    shut()

    if "--wait" in given:
        calls = looks.connected(washer)
        if calls is None:
            print("데이터베이스가 준비되지 않아 부름을 기다릴 수 없습니다. 지금 한 번만 살펴보려면 --wait를 빼고 실행해 주세요.")
            return 1
        print(f"'{calls.appliance}'를 살펴보라는 부름을 기다립니다. n8n이 하루에 한 번 부릅니다. 멈추려면 Ctrl+C.", flush=True)
        try:
            serve(calls, once, say=lambda text: print(text, flush=True))
        except KeyboardInterrupt:
            print("멈췄습니다.")
        return 0
    found = once()
    if found is None:
        print("꺼낼 제안이 없습니다. 고칠 만한 버릇이 보이지 않았거나, 고객의 답을 기다리는 제안이 이미 있습니다.")
    elif found.closed:
        print(f"'{found.feature}' 기능에서 {found.kind} 신호를 보았지만 고친 버전을 만들지 못했습니다. 7일 뒤에 다시 해 봅니다.")
    else:
        print(f"제안을 장부에 적었습니다. 휴대폰 화면을 열면 보입니다.\n  {found.words}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
