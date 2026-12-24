"""집 한 채: 세탁기 한 대와 휴대폰 하나. 본체 버튼, 휴대폰에 적은 글, 휴대폰이나 세탁기 마이크로 한 말이 모두 여기로 모인다.

Streamlit을 모른다. 화면은 view()가 주는 것을 그리고, 눌리거나 들은 것을 press(), say(), approve() 같은 함수로 알려 주기만 한다.
화면은 앞의 알림을 처리하는 중에도 다음 알림을 다른 스레드로 보낼 수 있다. 그래서 한 번에 한 스레드만 들어온다(alone).
요청의 상태가 바뀌면 기록(journal)에도 적는다. 기록이 꺼져 있어도 집은 그대로 돈다.
세탁기를 쓴 것(돌린 결과, 도중에 연 문, 본체에서 바꾼 값, 켜고 되돌린 기능)은 사용 기록(usage)에 적는다. 고칠 때를 찾는 데 쓴다.
요청의 상태 이름(접수, 되묻는 중, 설계됨, 검사 통과, 시험 통과, 승인 대기, 설치됨, 되돌림, 못 만듦)은 계획서의 것 그대로다.
쓰는 모습을 보고 에이전트가 먼저 꺼내는 제안(ideas)도 여기서 휴대폰에 띄우고 답을 받는다. 고친 버전도 고객이 넣으라고 해야 들어간다.
"""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass, replace
from functools import wraps
from pathlib import Path

from core.checker import Rejected
from core.package import save
from core.scenes import run_scenes
from core.setup import BROKEN, Refused, Setup, install, read_setup
from core.together import clashes
from core.washer import Step, Washer
from maker.daily import build, kept
from maker.make import Made, Talk, make
from maker.model import Busy, Declined, Model, NoAnswer, Offline, SignInNeeded, connected
from maker.recorded import NotPrepared, Recorded
from screen.commands import obey, stops
from screen.machine import Machine
from store.journal import Silent
from store.suggestions import Kept
from store.usage import Quiet, Unread
from watch.events import OFF, ON, Event
from watch.signals import UNDONE, Signal
from watch.suggest import DECLINED, FAILED, TAKEN, WAITING, Suggestion, change

WASHER_MIC = "세탁기 마이크"
PHONE_MIC = "휴대폰 마이크"
MAX_LETTERS = 400
MAX_NAME = 20  # 가족 이름의 가장 긴 길이
HELLO = "원하는 세탁을 말해 주세요. 세탁기에 없는 기능이면 새로 만들어서, 넣기 전에 먼저 보여 드릴게요."
STARTERS = ("밤에는 살살 탈수해 줘.", "운동복은 따로 관리해 줘.", "빨래에서 냄새가 안 나게 해 줘.", "120도로 삶아 줘.")
TOO_LONG = "만든 기능의 이름이나 주고받은 말이 너무 길어서 세탁기에 넣을 수 없어요. 처음 부탁부터 조금 짧게 다시 말해 주세요."
SEEN = object()  # say에 offer를 주지 않았다는 표시. 지금 것을 보고 한 말로 본다. None(화면에 기다리는 것이 없었다)과 다르다

_PLEASE = r"(?:줘요?|주세요|주라)?"
YES = re.compile(rf"(?:응|네|예|어|그래|좋아요?|오케이|맞아)*(?:(?:세탁기에)?(?:넣어|설치해|적용해|깔아|업데이트해){_PLEASE})?")
NO = re.compile(rf"(?:아니요?|아니야|아냐|싫어요?|됐어요?)*(?:(?:넣지|설치하지|적용하지)마(?:요|세요)?|취소(?:해)?{_PLEASE}|안(?:넣을래요?|할래요?))?")
CANCEL = re.compile(rf"(?:아니요?|됐어요?)*(?:취소|그만|그만둘래요?|안할래요?|됐어요?)(?:해)?{_PLEASE}")
UNSURE = re.compile(r"(?:[?？…]|\.\.)[\s.,!?？~…]*$")  # 되묻거나("네?") 망설이는("어...") 말의 끝
# 쓰던 기능을 고치자는 제안에만 통하는 대답. 새 기능을 보여 줄 때의 "바꿔 줘"는 다르게 만들어 달라는 말일 수 있어 예로 치지 않는다
FIX_YES = re.compile(rf"(?:응|네|예|어|그래|좋아요?|오케이|맞아)*(?:(?:그렇게)?(?:바꿔|고쳐|해){_PLEASE})?")
FIX_NO = re.compile(r"(?:아니요?|아니야|아냐|싫어요?|됐어요?|괜찮아요?)*(?:(?:바꾸지|고치지)마(?:요|세요)?|(?:지금)?그대로(?:둬요?|둘래요?|둘게요?|써요?|쓸래요?|쓸게요?)?)?")
KEEP = "알겠어요. 지금 그대로 둘게요. 같은 제안은 30일 동안 다시 꺼내지 않을게요."
PASS = "괜찮아요"  # 기능을 뺀 까닭을 묻는 말에, 대답하지 않고 넘어가는 단추


def alone(do):
    """한 번에 한 스레드만 집을 만지게 한다. 먼저 온 알림을 다 처리한 뒤에 다음 것을 받는다."""

    @wraps(do)
    def locked(self, *args, **kwargs):
        with self.lock:
            return do(self, *args, **kwargs)

    return locked


@dataclass
class Offer:
    """시험을 통과해 고객의 승낙을 기다리는 기능."""

    folder: Path
    title: str
    request: str | None = None  # 이 기능을 만든 요청이 기록에서 받은 번호
    idea: Suggestion | None = None  # 쓰는 모습을 보고 꺼낸 제안이면 그 제안. 고객이 시켜 만든 것이면 None


class Home:
    def __init__(self, folder: Path, model: Model | None = None, journal=None, book=None, who: str = "", usage=None, ideas=None) -> None:
        """book은 넣은 기능을 적는 기록부(주지 않으면 세탁기 폴더의 파일), who는 이 휴대폰을 쓰는 가족의 이름이다.

        usage는 세탁기를 쓴 기록을 적는 곳(store.usage)이다. 주지 않으면 적지 않는다.
        ideas는 쓰는 모습을 보고 꺼낸 제안의 장부(store.suggestions)다. 주지 않으면 꺼낼 제안이 없다.
        """
        self.folder = folder
        self.usage = usage if usage is not None else Quiet()
        self.ideas = ideas if ideas is not None else Kept()
        self.asking: Suggestion | None = None  # 기능을 뺀 까닭을 묻고 대답을 기다리는 제안
        self.who = "".join(letter for letter in str(who) if letter.isprintable()).strip()[:MAX_NAME]
        self.journal = journal if journal is not None else Silent()  # 요청의 상태를 적는 곳. 주지 않으면 적지 않는다
        self.request: str | None = None  # 지금 요청이 기록에서 받은 번호. 적지 못했으면 None
        self.lock = threading.RLock()  # 다시 들어갈 수 있는 잠금. say가 approve를 부르듯 안에서 서로 부른다
        self.machine = Machine(folder / "washer", book=book, who=self.who)
        self.model: Model = model if model is not None else (connected() or Recorded())
        self.fell = False  # 쓰던 AI가 키나 로그인을 받아 주지 않아 준비한 답으로 바꿨는가
        self.messages: list[dict] = []
        self.talk: Talk | None = None  # 되묻고 대답을 기다리는 요청
        self.asked: list[str] = []
        self.offer: Offer | None = None
        self.ticket = 0  # 고객의 대답을 기다리는 것(물음 묶음이나 제안)의 번호. 새로 생길 때마다 는다
        self.status = ""
        self.trail: list[str] = []  # 이번 요청이 지나온 상태
        self.last: Made | None = None  # 방금 만든 것. 만든 과정을 보여 줄 때 쓴다
        self.said: dict | None = None  # 세탁기가 화면 아래에 띄우거나 소리 내어 하는 말
        self.turn = 0  # 무엇이든 처리할 때마다 는다. 화면이 '기다리는 중'을 지울 때 본다
        self.setup = Setup()  # 마지막으로 읽은 세탁기의 기록. 처음부터 읽지 못하면 기능이 없는 모습이다
        self.unread = ""  # 기록을 읽지 못한 까닭. 읽었으면 빈 글
        self.shown = self._setup().number  # 고객의 화면이 마지막으로 보여 준 세탁기의 모습
        self._pushed = (0, 0)
        self._add("ai", HELLO)

    @property
    def prepared(self) -> bool:
        """AI가 연결되지 않아 미리 준비한 답을 쓰고 있는가."""
        return isinstance(self.model, Recorded)

    # 고객이 한 것 -----------------------------------------------------------

    @alone
    def say(self, text: str, via: str = "", minute: int | None = None, offer: object = SEEN) -> None:
        """휴대폰에 적었거나 마이크에 대고 한 말. minute는 세탁기가 도는 중일 때 화면이 보여 주던 시각.

        offer는 그 말을 할 때 화면에 떠 있던 물음이나 제안의 번호(view의 offer). 지금 번호와 다르면 아직 보지 못한 것이라 그 대답으로 치지 않는다.
        """
        self.turn += 1  # 빈 말에도 올린다. 휴대폰은 turn이 바뀌어야 기다리는 표시를 지운다
        text = " ".join(str(text).split())[:MAX_LETTERS]
        if not text:
            return
        self._add("me", text, via=via)
        first = len(self.messages)
        reply = self._hear(text, minute, saw=offer is SEEN or offer == self.ticket)
        if reply:
            self._add("ai", reply)
        if via == WASHER_MIC:  # 세탁기에 대고 말했으면 세탁기가 소리 내어 대답한다
            self._tell(" ".join(_aloud(message) for message in self.messages[first:]), aloud=True)

    @alone
    def press(self, name: str, minute: int | None = None) -> None:
        """본체에서 누른 것. 세탁기가 할 말이 있으면 세탁기 쪽에 띄운다."""
        self.turn += 1
        if name == "note":
            return self._push(minute)
        if name == "done":
            self._push(None)
        reply = self.machine.press(str(name), minute)
        self._used()
        if reply:
            self._tell(reply)

    @alone
    def approve(self, seen: int | None = None) -> str:
        """만든 기능을 세탁기에 넣는다. seen은 고객이 승낙할 때 보고 있던 세탁기의 모습(설정 번호)."""
        self.turn += 1
        if self.offer is None:
            return "지금은 넣을 기능이 없어요."
        if self.machine.busy():
            return self.machine.cannot("넣을")
        try:
            seen = self.shown if seen is None else seen
            setup = install(self.machine.home, self.offer.folder, seen, book=self.machine.book, by=self.who)
        except Refused as error:
            return str(error)
        feature = setup.features[-1]
        self.usage.add([Event(ON, self.machine.now(), feature.id, feature.version)])
        self.machine.updated(feature.title, f"my:{feature.id}")
        self._card("승인 대기", "설치됨")
        self.journal.mark(self.offer.request, "설치됨", feature=feature.id, version=feature.version)
        idea, self.offer = self.offer.idea, None
        self._mark("설치됨")
        if idea:
            self._shut(idea, TAKEN, feature.version)
            return f"고친 기능으로 바꿨어요. 다음부터 '{feature.title}' 기능은 고친 대로 돌아요. 마음에 안 들면 '되돌려 줘'라고 말해 주세요."
        how = "조작판의 '내 기능' 버튼으로 고를 수 있어요."
        if _sayable(feature.title):
            how = f"'{feature.title} 시작해 줘'라고 말하면 바로 돌아요. 조작판의 '내 기능' 버튼으로도 고를 수 있어요."
        return f"세탁기에 넣었어요. {how} 마음에 안 들면 '되돌려 줘'라고 말해 주세요."

    @alone
    def decline(self) -> str:
        self.turn += 1
        if self.offer is None:
            return "지금은 넣을 기능이 없어요."
        self._card("승인 대기", "넣지 않음")
        self.journal.end(self.offer.request, "넣지 않음")
        idea, self.offer, self.status, self.trail = self.offer.idea, None, "", []
        if idea:
            self._shut(idea, DECLINED)
            return KEEP
        return "넣지 않았어요. 세탁기는 그대로예요."

    @alone
    def undo(self, seen: int | None = None) -> str:
        """마지막으로 넣은 것을 되돌린다. seen은 되돌리기를 누를 때 휴대폰이 보여 주던 세탁기의 모습(설정 번호).

        말로 한 되돌리기에는 seen이 없다. 말에는 그때의 화면이 실려 오지 않아서, 지금 모습에서 되돌린다.
        """
        self.turn += 1
        before = self._setup()
        reply = self.machine.undo(seen)
        self._rolled_back(before)
        return reply

    @alone
    def act(self, name: str, seen: int | None = None) -> None:
        """휴대폰에서 누른 단추. 대답은 대화에 남긴다."""
        do = {"yes": lambda: self.approve(seen), "no": self.decline, "undo": lambda: self.undo(seen)}.get(name)
        if do:
            self._add("ai", do())

    # 화면에 줄 것 -----------------------------------------------------------

    @alone
    def view(self) -> dict:
        setup = self._setup()
        self.shown = setup.number
        self._raise(setup)
        waiting = self.ticket if self.offer or self.talk or self.asking else None  # 고객의 대답을 기다리는 것이 없으면 None
        quick, ideas = self._chips(setup)
        return {
            "washer": {**self.machine.snapshot(), "said": self.said, "intro": True, "offer": waiting},
            "phone": {
                "turn": self.turn,
                "status": self.status,
                "messages": list(self.messages),  # 그리는 동안 다른 알림이 대화를 늘려도 이 모습은 그대로다
                "seen": setup.number,
                "can_undo": setup.before is not None,
                "chips": [*quick, *ideas],
                "quick": len(quick),  # chips의 앞에서 몇 개가 지금 바로 되는 말인가. 그 뒤는 '말해 볼 것'이다
                "offer": waiting,
                "note": self._note(),
            },
        }

    def _setup(self) -> Setup:
        """세탁기에 들어 있는 것. 기록을 읽지 못하면 까닭을 적어 두고 마지막으로 읽은 모습을 준다."""
        try:
            self.setup, self.unread = read_setup(self.machine.home, book=self.machine.book), ""
        except Refused as error:
            self.unread = str(error)
        return self.setup

    def _note(self) -> str:
        """휴대폰 머리말 아래에 적는 말. 진짜 AI가 답하고 있으면 아무것도 적지 않는다."""
        if not self.prepared:
            return ""
        if self.fell:
            return "AI 키나 로그인이 받아들여지지 않아 미리 준비한 답으로 보여 줘요"
        return "AI가 연결되지 않아 미리 준비한 답으로 보여 줘요"

    def _chips(self, setup: Setup) -> tuple[list[str], list[str]]:
        """지금 눌러서 할 수 있는 말. 앞은 바로 되는 말이고, 뒤는 새 기능을 만들 때 말해 볼 것이다."""
        if self.offer:
            return [], []
        if self.talk:
            answer = self.model.answer(self.talk.text) if self.prepared else ""
            return ([answer] if answer else []), []
        if self._playing():
            return ["멈춰 줘"], []
        ideas = list(self.model.requests() if self.prepared else STARTERS)
        if self.machine.busy():  # 멈춰 둔 동안에는 다른 것을 시작하거나 되돌릴 수 없다
            return ["계속해 줘"], ideas
        quick = [f"{feature.title} 시작해 줘" for feature in setup.features[-2:] if _sayable(feature.title)]
        if setup.before is not None:
            quick.append("되돌려 줘")
        if self.asking:  # 물음에 대답하지 않고 넘어가는 길을 맨 앞에 둔다
            quick.insert(0, PASS)
        return quick, ideas

    def _playing(self) -> bool:
        return self.machine.run is not None and self.machine.run.playing

    # 말을 알아듣기 ----------------------------------------------------------

    def _hear(self, text: str, minute: int | None, saw: bool) -> str | None:
        """saw는 지금 기다리는 물음이나 제안을 화면에서 보고 한 말인가."""
        plain = re.sub(r"[\s.,!?~]", "", text)
        if self.offer:
            # 보지 못한 제안, 글자가 하나도 없는 말("..."), 되묻거나 망설이는 말("네?", "어...")은 예도 아니오도 아니다
            sure = saw and plain and not UNSURE.search(text)
            fix = self.offer.idea is not None
            if sure and (YES.fullmatch(plain) or (fix and FIX_YES.fullmatch(plain))):
                return self.approve()
            if sure and (NO.fullmatch(plain) or (fix and FIX_NO.fullmatch(plain))):
                return self.decline()
            reply = self._order(text, minute)
            if reply is not None:
                return reply
            if fix:
                return f"먼저 '{self.offer.title}' 기능을 고친 것으로 바꿀지 정해 주세요. '바꿔 줘'나 '그대로 둘래'라고 말하면 돼요."
            return f"먼저 '{self.offer.title}' 기능을 세탁기에 넣을지 정해 주세요. '넣어 줘'나 '넣지 마'라고 말하면 돼요."
        if self.asking and saw:  # 기능을 뺀 까닭을 물었다. 물음이 뜨기 전에 한 말은 그 대답이 아니다
            if plain and not UNSURE.search(text) and (NO.fullmatch(plain) or CANCEL.fullmatch(plain) or FIX_NO.fullmatch(plain)):
                idea, self.asking = self.asking, None
                self._shut(idea, DECLINED)
                return "알겠어요. 같은 것은 30일 동안 다시 여쭙지 않을게요."
            reply = self._order(text, minute)  # 버튼을 누른 것과 같은 짧은 말은 대답이 아니다. 그대로 하고 물음은 그대로 기다린다
            return reply if reply is not None else self._answer(text)
        if self.talk:
            if not saw:  # 물음이 화면에 뜨기 전에 한 말은 그 대답이 아니다. AI에게 보내지 않는다
                reply = self._order(text, minute)
                return reply if reply is not None else "아직 앞의 부탁을 만드는 중이었어요. 휴대폰에 뜬 물음을 보고 대답해 주세요."
            if self._playing() and stops(text):  # 멈추라는 말은 물음의 대답이 아니다. 무엇이 멈추라는 말인지는 commands가 안다
                return self._order(text, minute)
            if CANCEL.fullmatch(plain):
                self._close("그만둠")
                return "알겠어요. 만들던 것은 그만둘게요."
            self.talk.turns.append(("\n".join(self.asked), text))  # 그 밖의 말은 모두 물음에 대한 대답이다
            self.journal.mark(self.request, "접수")  # 기록에서는 대답을 들은 요청을 다시 받은 것으로 적는다. 이미 대답한 물음을 n8n이 뒤늦게 알리지 않는다
            return self._make()
        reply = self._order(text, minute)
        if reply is not None:
            return reply
        if self.unread:  # 기록을 읽지 못하면 넣은 기능을 부르는 말도 알아듣지 못하고, 새로 만들어도 넣지 못한다
            return self.unread
        self.talk, self.trail = Talk(text), []
        self.request = self.journal.open(text)  # 기록에는 '접수'로 적힌다
        self._mark("접수")
        return self._make()

    def _order(self, text: str, minute: int | None) -> str | None:
        """버튼을 누른 것과 같은 짧은 말이면 그대로 한다."""
        before = self._setup()
        reply = obey(text, self.machine, minute)
        self._used()
        self._rolled_back(before)
        return reply

    def _make(self) -> str | None:
        """AI에게 맡긴다. 되묻거나, 못 만든다고 하거나, 시험까지 통과한 기능을 내놓는다."""
        try:
            made = make(self.model, self.talk, self._step, look_twice=not self.prepared)
        except SignInNeeded:
            self.model, self.fell = Recorded(), True
            return self._make()
        except NotPrepared as error:
            return self._unprepared(str(error))
        except (NoAnswer, Busy, Offline, Declined) as error:
            reply = _trouble(error, asked=bool(self.talk.turns))
            self._close("AI가 답하지 못함")
            return reply
        self.last = made
        self._record(made)
        self.journal.fill(self.request, lane=made.design.lane)
        if made.status == "되묻는 중":
            self.asked = [ask.question for ask in made.design.asks]
            self.ticket += 1
            self._add("ai", "만들기 전에 이것만 알려 주세요. 한 번에 이어서 대답해도 돼요.", asks=self.asked)
            return None
        if made.status == "못 만듦":
            self.talk = None
            sorry = made.design.why if not made.tries else "만들어 봤지만 가상 세탁기 시험을 통과하지 못해서 세탁기에 넣지 않았어요. 조금 다르게 말해 주세요."
            self.journal.fill(self.request, why=sorry)
            return sorry
        try:
            folder = save(self.folder / "made", made.design.id, made.design.title, made.code, made.scenes, self.talk.words())
        except ValueError:  # AI가 지은 제목이나 주고받은 말이 꾸러미에 적을 수 있는 길이를 넘었다
            self._close("말이나 제목이 너무 김")
            return TOO_LONG
        self.offer, self.talk = Offer(folder, made.design.title, self.request), None
        self.ticket += 1
        self._mark("승인 대기")
        feature, version = folder.parent.name, int(folder.name.removeprefix("v"))
        self.journal.pack(self.request, feature, version, made.design.title, made.code, list(made.scenes))
        self.journal.mark(self.request, "승인 대기", title=made.design.title, feature=feature, version=version)
        self._add("ai", "새 기능을 만들었어요. 세탁기에 넣기 전에 어떻게 도는지 봐 주세요.", card=_card(made))
        # 켜 둔 기능들과 함께 돌려 본다. 부딪히면 넣기 전에 알려서 고객이 정하게 한다
        found = clashes(self.machine.home, folder, book=self.machine.book)
        return " ".join(clash.text() for clash in found) + " 그래도 넣을지 정해 주세요." if found else None

    # 쓰는 모습을 보고 꺼낸 제안 --------------------------------------------

    def _raise(self, setup: Setup) -> None:
        """장부에서 답을 기다리는 제안을 꺼내 휴대폰에 띄운다. 고객이 다른 것에 답하는 중이면 그 뒤로 미룬다. 한 번에 하나다."""
        if self.offer or self.talk or self.asking or self.unread:
            return
        try:
            idea = next((one for one in self.ideas.read() if one.state == WAITING), None)
        except Unread:  # 장부를 읽지 못하면 꺼내지 않는다. 다음에 화면을 그릴 때 다시 본다
            return
        if idea is None:
            return
        if idea.kind == UNDONE and idea.new is None:  # 까닭을 묻는 말만 있다. 대답을 들으면 그 자리에서 만든다
            if not self.prepared:  # 준비한 답으로는 고쳐 만들 수 없다. AI가 연결된 때에 묻는다
                self.asking = idea
                self.ticket += 1
                self._add("ai", idea.words)
            return
        folder = self.folder / "made" / idea.feature / f"v{idea.new}"
        now = setup.get(idea.feature)
        card = _fix_card(idea, folder) if now is not None and now.version == idea.version else None
        if card is None:  # 그사이 그 기능이 바뀌었거나 빠졌거나, 만들어 둔 꾸러미가 없다. 보여 주지 않고 닫는다
            self._shut(idea, FAILED)
            return
        self.offer, self.trail = Offer(folder, card["title"], idea.request, idea), []
        self.ticket += 1
        self._mark("승인 대기")
        self._add("ai", idea.words, card=card)

    def _answer(self, text: str) -> str | None:
        """기능을 뺀 까닭을 들었다. 그 말을 고객의 말로 삼아 고친 버전을 만들어 보여 준다."""
        idea, self.asking = self.asking, None
        old = kept(self.machine.home, idea.feature, idea.version, book=self.machine.book, past=True)
        if old is None:
            self._shut(idea, FAILED)
            return "그 기능의 파일을 찾지 못해 고쳐 만들지 못했어요. 원하는 기능을 처음부터 말해 주세요."
        try:
            events = self.usage.read()
        except Unread:
            events = []  # 뺀 기능은 예전 것과 견주지 않는다. 기록이 없어도 고객의 대답만으로 만든다
        self.trail = []
        self._mark("접수")
        signal = Signal(idea.kind, idea.feature, idea.version, idea.seen, idea.ask)
        try:
            built = build(self.model, signal, old, events, self.machine.now(), self.folder / "made", self.journal, answer=text, tell=self._mark)
        except SignInNeeded:  # 준비한 답으로는 고쳐 만들 수 없다. 제안은 장부에 그대로 두고, AI가 연결된 때에 다시 묻는다
            self.model, self.fell, self.status, self.trail = Recorded(), True, "", []
            return "AI 키나 로그인이 받아들여지지 않아 지금은 고쳐 만들 수 없어요. 세탁기는 그대로예요."
        except (NoAnswer, Busy, Offline, Declined) as error:
            self.asking, self.status, self.trail = idea, "", []  # 물음은 그대로 둔다. 다시 대답하면 다시 만든다
            return _trouble(error, asked=False)
        improved = built.proposal.improved
        self.last = improved.made if improved else None
        if built.folder is None:
            self._shut(idea, FAILED)
            return "말씀하신 대로 고쳐 봤지만 가상 세탁기 시험을 통과하지 못해서 넣지 않았어요. 세탁기는 그대로예요."
        self.offer = Offer(built.folder, old.title, built.request, replace(idea, new=built.version))
        self.ticket += 1
        self._mark("승인 대기")
        card = {**_card(improved.made), "title": old.title, "fix": True, "compared": False, "change": []}
        self._add("ai", "말씀하신 대로 고쳐 봤어요. 세탁기에 넣기 전에 어떻게 도는지 봐 주세요.", card=card)
        return None

    def _shut(self, idea: Suggestion, state: str, new: int | None = None) -> None:
        """제안을 장부에서 닫는다. 적지 못해도 집은 그대로 돈다.

        닫은 때는 꺼낸 때보다 이르지 않게 적는다. 화면을 새로 켜면 세탁기의 달력이 진짜 시계로 돌아가는데, 제안은 앞서간 달력으로 적혀 있다.
        """
        try:
            self.ideas.close(idea.id, state, max(self.machine.now(), idea.raised), new)
        except Unread:
            pass

    def _unprepared(self, sorry: str) -> str:
        """준비한 말이 아닐 때 할 말. 되물음에 준비하지 않은 대답을 했으면 그 대답만 빼고 물음은 그대로 기다린다."""
        if self.talk.turns and self.model.answer(self.talk.text):
            self.talk.turns.pop()
            asked = len(self.trail) - self.trail[::-1].index("되묻는 중")  # 되물은 데까지. 대역으로 바꾸기 전의 AI가 그 뒤로 더 나아갔을 수 있다
            self.status, self.trail = "되묻는 중", self.trail[:asked]
            self.journal.mark(self.request, "되묻는 중")  # 대답으로 치지 않았으니 기록도 다시 대답을 기다린다
            return f"{sorry} 휴대폰 화면 아래의 준비한 대답을 누르거나, 그만두려면 '그만둘래요'라고 말해 주세요."
        self._close("준비한 말이 아님")
        if self._playing():  # 도는 중에는 휴대폰에 '멈춰 줘'만 보인다
            return f"{sorry} 세탁이 끝나면 휴대폰의 '말해 볼 것'에서 고를 수 있어요."
        return f"{sorry} 휴대폰의 '말해 볼 것'에서 골라 주세요."

    # 적어 두기 --------------------------------------------------------------

    def _add(self, who: str, text: str, **more) -> None:
        self.messages.append({"id": len(self.messages) + 1, "who": who, "text": text, **more})

    def _mark(self, status: str) -> None:
        self.status = status
        self.trail.append(status)

    def _step(self, status: str) -> None:
        """AI가 일하는 동안 알려 주는 상태. 화면에 보이고 기록에도 남는다."""
        self._mark(status)
        self.journal.mark(self.request, status)

    def _record(self, made: Made) -> None:
        """AI가 쓴 설계서와, 코드를 쓸 때마다 장면을 돌린 결과를 기록에 남긴다."""
        self.journal.spec(self.request, len(self.talk.turns), made.design.model_dump())
        for attempt, tried in enumerate(made.tries, 1):
            scenes = [
                {"scene": result.title, "passed": result.ok, "log": {"problems": list(result.problems), "timetable": timetable(result.washer)}}
                for result in tried.results
            ] or [{"scene": "", "passed": False, "log": {"problems": list(tried.problems)}}]  # 검사기가 막아 장면을 돌리지 못했다
            self.journal.wrote(self.request, attempt, tried.code, list(tried.problems))  # 떨어진 코드도 남긴다
            self.journal.tested(self.request, attempt, scenes)

    def _close(self, why: str = "") -> None:
        """만들던 것을 접는다. why는 끝까지 가지 못한 까닭이고 기록에 남는다."""
        if why:
            self.journal.end(self.request, why)
        self.talk, self.status, self.trail = None, "", []

    def _tell(self, text: str, aloud: bool = False) -> None:
        self.said = {"id": (self.said or {"id": 0})["id"] + 1, "text": text, "aloud": aloud}

    def _card(self, state: str, new: str) -> None:
        for message in reversed(self.messages):
            if message.get("card", {}).get("state") == state:
                message["card"]["state"] = new
                return

    def _rolled_back(self, before: Setup) -> None:
        """되돌렸으면 적어 둔다. 카드는 이번에 세탁기에서 빠진 기능의 것만 '되돌림'으로 바꾼다."""
        after = self._setup()
        if after.number == before.number:
            return
        left = {(feature.id, feature.version) for feature in after.features}
        out = [feature for feature in before.features if (feature.id, feature.version) not in left]
        for feature in out:
            self.journal.back(feature.id, feature.version)
        self.usage.add([Event(OFF, self.machine.now(), feature.id, feature.version) for feature in out])
        gone = {feature.title for feature in out}
        for message in reversed(self.messages):
            card = message.get("card", {})
            if card.get("state") == "설치됨" and card["title"] in gone:
                card["state"] = "되돌림"
                gone.discard(card["title"])  # 같은 제목의 옛 카드는 그대로 둔다
        self._mark("되돌림")

    def _used(self) -> None:
        """세탁기가 쌓아 둔 사용 기록(끝났거나 그만둔 일)을 가져다 적는다. 적지 못해도 세탁기는 그대로 돈다."""
        events, self.machine.happened = self.machine.happened, ()
        if events:
            self.usage.add(events)

    def _push(self, minute: int | None) -> None:
        """세탁기가 보낸 알림을 휴대폰에 띄운다. 화면이 보여 준 시각까지만. 기록에도 남겨 화면 밖(n8n)으로도 나가게 한다."""
        run = self.machine.run
        if run is None:
            return
        sent = self._pushed[1] if self._pushed[0] == run.id else 0
        notes = [(at, text) for at, text in run.washer.notes if text.startswith("알림: ") and (minute is None or at <= minute)]
        for at, text in notes[sent:]:
            self._add("push", text.removeprefix("알림: "), time=run.washer.clock(at))
            self.journal.push(text.removeprefix("알림: "), run.washer.clock(at))
        self._pushed = (run.id, max(sent, len(notes)))


def _sayable(title: str) -> bool:
    """말로 부를 수 있는 제목인가. 글자나 숫자가 하나도 없으면 '… 시작해 줘'라고 해도 그 기능을 알아듣지 못한다."""
    return any(map(str.isalnum, title))


def _trouble(error: Exception, asked: bool) -> str:
    """AI가 말썽일 때 할 말. 되물은 뒤(asked)였으면 대화를 닫으므로 대답이 아니라 처음 부탁부터 다시 말하게 한다."""
    again = "처음 부탁부터 다시 말해 주세요." if asked else "다시 말해 주세요."
    if isinstance(error, Busy):
        return f"AI를 오늘 쓸 수 있는 횟수를 다 썼어요. 내일 {again}" if error.today else f"AI에 요청이 너무 많이 몰렸어요. 잠시 뒤에 {again}"
    if isinstance(error, Offline):
        return f"AI에 연결하지 못했어요. 인터넷 연결을 확인하고 {again}"
    if isinstance(error, Declined):
        return f"AI가 요청을 받지 않았어요({error.status}). 잠시 뒤에 {again}"
    return f"AI에게서 쓸 수 있는 답을 받지 못했어요. {again if asked else '한 번 더 말해 주세요.'}"


def _aloud(message: dict) -> str:
    if "card" in message:
        return f"{message['card']['title']} 기능을 만들었어요. 휴대폰에서 시간표를 보고, 넣으려면 넣어 줘라고 말해 주세요."
    return " ".join([message["text"], *message.get("asks", [])])


def _card(made: Made) -> dict:
    """승낙을 받기 전에 보여 주는 것: 알아들은 것, AI가 정한 것, 시험한 장면마다의 시간표."""
    design = made.design
    return {
        "title": design.title,
        "state": "승인 대기",
        "said": [[value.what, value.value] for value in design.said],
        "assumed": [[value.what, value.value, value.why] for value in design.assumed],
        "scenes": [{"title": result.title, "rows": timetable(result.washer)} for result in made.results],
    }


def _fix_card(idea: Suggestion, folder: Path) -> dict | None:
    """만들어 둔 고친 버전을 보여 주는 카드. 꾸러미가 없거나, 그 제안의 것이 아니거나, 지금의 검사와 시험을 통과하지 못하면 None."""
    try:
        about = json.loads((folder / "feature.json").read_text(encoding="utf-8"))
        scenes = json.loads((folder / "scenes.json").read_text(encoding="utf-8"))
        if about["improves"] != idea.version:
            return None
        results = run_scenes((folder / "feature.py").read_text(encoding="utf-8"), scenes)
        title = str(about["title"])
    except (*BROKEN, Rejected):
        return None
    if not results or not all(result.ok for result in results):
        return None
    return {
        "title": title,
        "state": "승인 대기",
        "fix": True,  # 새 기능이 아니라 쓰던 기능을 고친 것이다. 휴대폰은 단추의 말을 '바꾸기'로 적는다
        "compared": True,  # 예전 기능과 나란히 돌려 고칠 것만 달라졌는지 본 것이다
        "said": [],
        "assumed": [],
        "change": change(idea.kind, idea.ask),
        "scenes": [{"title": result.title, "rows": timetable(result.washer)} for result in results],
    }


def timetable(washer: Washer) -> list[list[str]]:
    """세탁기가 한 일을 시각과 쉬운 말로."""
    rows = [(step.start, 0, _work(step)) for step in washer.steps]
    rows += [(at, 1, text.replace("알림: ", "휴대폰으로 알림: ")) for at, text in washer.notes]
    rows.append((washer.minute, 2, "끝" if washer.state == "END" else "멈춤"))
    return [[washer.clock(at), text] for at, _, text in sorted(rows)]


def _work(step: Step) -> str:
    number = f"{step.value:g}" if step.value is not None else ""
    took = _long(step.end - step.start)
    if step.action == "wash":
        return f"세탁 {number}도, {took}"
    if step.action == "spin":
        return f"탈수 {number}, {took}"
    if step.action == "rinse":
        return f"{step.detail}, {took}"
    if step.action == "tumble":
        return f"통을 살살 돌림, {took}"
    return f"{step.detail}, {took}"


def _long(minutes: int) -> str:
    hours, rest = divmod(minutes, 60)
    return " ".join(part for part in (f"{hours}시간" if hours else "", f"{rest}분" if rest or not hours else "") if part)
