// 휴대폰 화면. 채팅으로 세탁기에 말하고, 마이크로도 말한다. Streamlit 부품으로 쓴다.
// 무엇을 할지는 여기서 정하지 않는다. 적거나 누른 것을 밖(파이썬)에 알리고, 받은 대화를 그대로 그린다.
import { canListen, listen, WHY } from "./speech.js";

const MIC = '<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3" fill="currentColor"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3M8.5 21h7" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>';
const CHECK = '<svg viewBox="0 0 18 18" width="18" height="18" aria-hidden="true"><circle cx="9" cy="9" r="9" fill="#000"/><path d="M5.2 9.3l2.6 2.6 5-5.3" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const ENDS = { 설치됨: "세탁기에 넣었어요", "넣지 않음": "넣지 않았어요", 되돌림: "되돌렸어요" };
// 쓰던 기능을 고친 카드(card.fix)는 넣는다는 말 대신 바꾼다는 말을 쓴다
const FIX_ENDS = { ...ENDS, 설치됨: "고친 기능으로 바꿨어요", "넣지 않음": "지금 그대로 두었어요" };
// 받는 상태 이름은 계획서의 말이다. 머리의 알약에는 고객의 말로 바꿔 보여 주고, 모르는 이름은 받은 대로 보여 준다
const MAKING = "만드는 중";
const STATES = { "되묻는 중": "대답을 기다려요", "승인 대기": "넣을지 정해 주세요", 설치됨: "세탁기에 넣었어요", 되돌림: "되돌렸어요", "못 만듦": "만들지 못했어요", 접수: MAKING, 설계됨: MAKING, "검사 통과": MAKING, "시험 통과": MAKING };
const FIX_STATES = { "승인 대기": "바꿀지 정해 주세요", 설치됨: "고친 기능으로 바꿨어요" }; // 맨 아래 카드가 쓰던 기능을 고친 것일 때
const YOURS = ["되묻는 중", "승인 대기"]; // 고객의 대답을 기다리는 상태. 알약의 점이 켜진다
const FIRST = { yes: "세탁기에 넣고 있어요", undo: "되돌리고 있어요" }; // 누른 단추 → 기다림의 처음 글. 그 밖에는 '잠시만요'
// 말을 보내고 지난 초 → 기다림의 둘째 줄. 화면이 아는 것은 지난 시간뿐이라 어느 단계인지는 지어내지 않는다
const SLOW = [
  [3, "새 기능을 만들게 되면 코드를 쓰고, 안전 검사를 하고, 가상 세탁기에서 돌려 본 뒤에 보여 드려요. 1분쯤 걸릴 수 있어요."],
  [60, "시험에서 걸리면 고쳐서 다시 써요. 조금만 더 기다려 주세요."],
  [180, "아직 만들고 있어요. 고쳐 쓰기를 거듭하면 몇 분 더 걸릴 수 있어요."],
];

function el(tag, className = "", text = "") {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}

export function createPhone(host) {
  const phone = el("div", "phone");
  const screen = el("div", "screen");
  const top = el("header", "top");
  const who = el("p", "who");
  const state = el("span", "state");
  who.append(el("b", "", "우리 집 세탁기"), state);
  const note = el("p", "note");
  top.append(who, note);
  const log = el("ol", "log");
  log.setAttribute("role", "log");
  log.setAttribute("aria-label", "세탁기와 나눈 말");
  const chips = el("div", "chips");
  const hint = el("p", "hint");
  hint.setAttribute("role", "status");
  const write = el("form", "write");
  const mic = el("button", "mic");
  mic.type = "button";
  mic.innerHTML = MIC;
  mic.setAttribute("aria-label", "휴대폰 마이크로 말하기");
  mic.setAttribute("aria-pressed", "false");
  const box = el("textarea");
  box.rows = 1;
  box.placeholder = "할 말을 적어 주세요";
  box.setAttribute("aria-label", "세탁기에 할 말");
  const sendButton = el("button", "send", "보내기");
  write.append(mic, box, sendButton);
  screen.append(top, log, chips, hint, write);
  phone.append(screen);
  host.append(phone);

  const shown = new Map(); // 대화의 번호 → 그린 것
  let data = null;
  let waiting = []; // 대답을 기다리는 동안 먼저 보여 주는 것
  let waitClock = 0;
  let ear = null; // 듣는 중이면 그만 듣게 하는 함수
  let hearing = null; // 지금의 듣기. 끊은 듣기가 뒤늦게 내놓는 글을 가려낸다
  let starts = null; // 첫 화면에서 인사말 아래에 두는 '말해 볼 것'
  let shelved = ""; // 선반에 마지막으로 그린 내용
  const api = { send: () => {}, receive, dispose, fromWasher };

  const minute = () => {
    const now = globalThis.washer3d?.peek?.();
    return now?.playing ? Math.floor(now.minute) : null;
  };
  const down = () => { log.scrollTop = log.scrollHeight; };
  const atEnd = () => log.scrollHeight - log.scrollTop - log.clientHeight < 80; // 맨 아래를 보고 있나. 위를 읽는 중이면 자리를 지킨다
  const grow = () => {
    box.style.height = "44px";
    if (!box.value) return; // 빈 칸은 한 줄. 좁은 화면에서 안내 글이 두 줄로 접혀도 그 높이를 따라가지 않는다
    box.style.height = `${Math.min(110, box.scrollHeight + 2)}px`;
  };

  function busy(on) {
    sendButton.disabled = on;
    mic.setAttribute("aria-disabled", String(on)); // 초점은 남겨 두고 못 쓴다는 것만 알린다. 누르면 아무 일도 없다
    for (const button of phone.querySelectorAll(".chips button:not(.more), .starts button:not(.more), .choose button, .back")) button.disabled = on;
  }

  // 기다림은 대답이 와서 turn이 바뀔 때만 푼다. 시간이 지났다고 풀면 같은 말을 다시 보내게 되어 두 번 처리된다
  function wait(mine, name, first) {
    hush();
    const line = el("li", "ai wait new");
    const ring = el("span", "ring");
    const words = el("span", "", first ?? FIRST[name] ?? "잠시만요");
    const secs = el("span", "secs");
    ring.setAttribute("aria-hidden", "true");
    secs.setAttribute("aria-hidden", "true"); // 1초마다 바뀌는 글자를 대화(role=log)가 읽지 않게 한다
    const said = el("p");
    said.append(ring, words, secs);
    const more = el("small");
    line.append(said, more);
    waiting = mine ? [mine, line] : [line];
    log.append(...waiting);
    busy(true);
    down();
    if (name !== "say") return;
    const since = Date.now();
    waitClock = setInterval(() => {
      const passed = Math.round((Date.now() - since) / 1000);
      if (passed < 3) return;
      if (!secs.textContent) words.textContent = "말씀을 살펴보고 있어요"; // 3초를 넘기면 새 기능을 만드는 긴 일일 수 있다
      globalThis.washer3d?.think?.(true); // 세탁기 쪽 고리도 돌린다. 세탁기는 제 소식을 받으면 고리를 끄므로 매초 다시 알린다
      secs.textContent = passed < 60 ? `${passed}초째` : `${Math.floor(passed / 60)}분 ${passed % 60}초째`;
      const now = SLOW.findLast(([from]) => passed >= from)[1];
      if (more.textContent === now) return; // 같은 글도 다시 적으면 화면을 읽어 주는 프로그램이 또 읽는다
      const near = atEnd();
      more.textContent = now;
      if (near) down(); // 늘어난 줄이 대화 아래로 가려지지 않게 한다
    }, 1000);
  }

  function clear() {
    clearInterval(waitClock);
    globalThis.washer3d?.think?.(false);
    for (const node of waiting) node.remove();
    waiting = [];
    busy(false);
    if (!ear) hint.textContent = ""; // 듣는 중의 안내는 듣기가 끝날 때 지운다
  }

  function bubble(text, via) {
    const mine = el("li", "me new");
    mine.append(el("p", "", text));
    if (via) mine.append(el("small", "", `${via}로 말했어요`));
    return mine;
  }

  function say(text, via = "") {
    text = text.trim();
    if (!/[^\s\x1c-\x1f\x85]/.test(text) || waiting.length) return; // 파이썬이 빈 말로 보는 글자뿐이면 보내지 않는다. 보내면 turn이 오르지 않아 기다림이 풀리지 않는다
    wait(bubble(text, via), "say");
    api.send({ name: "say", text, via, minute: minute(), offer: data.offer ?? null }); // offer: 이 말을 할 때 화면에 떠 있던 제안. 보지 못한 제안을 승낙한 것으로 읽지 않게 한다
  }

  function act(name, words) {
    if (waiting.length) return;
    wait(null, name, words);
    api.send({ name, seen: data.seen });
  }

  /** 세탁기 마이크로 한 말. 보내는 것은 세탁기 화면이 하고, 여기서는 말풍선과 기다림만 미리 그린다. */
  function fromWasher(text) {
    if (waiting.length) return;
    wait(bubble(text, "세탁기 마이크"), "say");
  }

  write.onsubmit = (event) => {
    event.preventDefault();
    const text = box.value;
    if (!text.trim() || waiting.length) return;
    box.value = "";
    grow();
    say(text);
  };
  box.oninput = grow;
  box.onkeydown = (event) => {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) return; // 한글을 짜 맞추는 중에는 보내지 않는다
    event.preventDefault();
    write.requestSubmit();
  };

  function quiet() {
    ear = hearing = null;
    mic.setAttribute("aria-pressed", "false");
    box.placeholder = "할 말을 적어 주세요";
    hint.textContent = "";
  }

  // 듣는 중에 다른 길(보내기, 말 단추, 세탁기 마이크)로 말이 나가면 듣기를 끊는다. 끊긴 듣기가 뒤늦게 내놓는 글은 버려서 같은 말이 두 번 가지 않게 한다
  function hush() {
    if (!ear) return;
    const stop = ear;
    hearing.cut = true;
    quiet();
    stop();
  }

  mic.onclick = () => {
    if (waiting.length) return; // 기다리는 동안에는 들어도 보낼 수 없다
    if (ear) return void ear(); // 한 번 더 누르면 그만 듣고 보낸다
    if (!canListen()) return void (hint.textContent = WHY.unsupported.replace("휴대폰 화면에 글로", "아래에 글로"));
    const mine = { cut: false };
    hearing = mine;
    mic.setAttribute("aria-pressed", "true");
    box.placeholder = "듣고 있어요";
    hint.textContent = "말을 마치면 알아서 보내요.";
    const stop = listen({
      heard: (text) => { if (mine.cut) return; box.value = text; grow(); },
      done: (text) => { if (mine.cut) return; quiet(); box.value = ""; grow(); say(text, "휴대폰 마이크"); },
      failed: (why) => { if (mine.cut) return; quiet(); hint.textContent = WHY[why].replace("휴대폰 화면에 글로", "아래에 글로"); },
    });
    if (hearing === mine) ear = stop; // 시작도 못 하고 끝난 듣기를 듣는 중으로 남기지 않는다
  };

  // 받은 대화를 그린다 --------------------------------------------------------
  function proof(passed, how) {
    const row = el("li");
    row.innerHTML = CHECK;
    row.append(el("span", "", passed), el("small", "", how));
    return row;
  }

  function card(view, latest) {
    const node = el("section", "card");
    node.append(el("h3", "", view.title));
    // 카드는 안전 검사와 모든 상황을 통과한 기능에만 만들어진다. 그 사실을 승낙받는 자리에 적는다
    const proofs = el("ul", "proof");
    proofs.append(proof("안전 검사를 통과했어요", "세탁기에 허용된 동작만 써요. 물 온도와 탈수 세기는 한계를 넘을 수 없어요."));
    if (view.scenes.length) proofs.append(proof(`가상 세탁기에서 ${view.scenes.length}가지 상황으로 돌려 봤어요`, "모두 정한 대로 돌았어요. 아래 시간표에서 볼 수 있어요."));
    if (view.compared) proofs.append(proof("지금 쓰는 기능과 나란히 돌려 봤어요", "빨래하는 방법은 그대로이고, 고치기로 한 것만 달라졌어요."));
    node.append(proofs);
    if (view.change?.length) {
      const list = el("dl", "change");
      for (const [what, before, after] of view.change) {
        const to = el("dd");
        to.append(el("span", "was", `지금 ${before}`), el("b", "", `고친 뒤 ${after}`));
        list.append(el("dt", "", what), to);
      }
      node.append(el("h4", "", "달라지는 것"), list);
    }
    if (view.said.length) {
      const list = el("dl");
      for (const [what, value] of view.said) list.append(el("dt", "", what), el("dd", "", value));
      node.append(el("h4", "", "말씀하신 것"), list);
    }
    if (view.assumed.length) node.append(el("h4", "", "말씀이 없어서 AI가 정한 것"));
    for (const [what, value, why] of view.assumed) {
      const set = el("p", "set", `${what}: ${value}`);
      set.append(el("small", "", why));
      node.append(set);
    }
    if (view.scenes.length) node.append(el("h4", "", "돌려 본 시간표"));
    const folds = view.scenes.map((scene, i) => {
      const fold = el("details");
      fold.open = i === 0;
      const table = el("table");
      for (const [time, text] of scene.rows) {
        const row = el("tr");
        row.append(el("td", "", time), el("td", "", text));
        table.append(row);
      }
      fold.append(el("summary", "", scene.title), table);
      return fold;
    });
    const foot = el("div");
    node.append(...folds, foot);
    let drawn = "";
    const draw = (now, isLatest) => {
      const open = now.state === "승인 대기";
      const undo = now.state === "설치됨" && isLatest && data.can_undo;
      if (drawn === `${now.state}/${undo}`) return; // 그대로면 다시 그리지 않는다. 다시 그리면 누르려던 단추에서 초점이 떠난다
      drawn = `${now.state}/${undo}`;
      if (!open && !node.classList.contains("done")) { // 정한 그때 한 번만 접는다. 그 뒤에 고객이 다시 연 시간표는 닫지 않는다
        node.classList.add("done");
        for (const fold of folds) fold.open = false;
      }
      foot.className = open ? "foot open" : "foot";
      foot.replaceChildren();
      if (open) {
        const choose = el("div", "choose");
        const yes = el("button", "yes", view.fix ? "고친 기능으로 바꾸기" : "세탁기에 넣기");
        const no = el("button", "no", view.fix ? "지금 그대로 쓰기" : "넣지 않기");
        yes.type = no.type = "button";
        yes.onclick = () => act("yes", view.fix ? "고친 기능으로 바꾸고 있어요" : undefined);
        no.onclick = () => act("no");
        choose.append(yes, no);
        foot.append(el("p", "sure", view.fix ? "바꾼 뒤에도 되돌릴 수 있어요." : "넣은 뒤에도 되돌릴 수 있어요."), choose);
        return;
      }
      const end = el("p", "end", (view.fix ? FIX_ENDS : ENDS)[now.state] ?? now.state);
      if (undo) {
        const back = el("button", "back", "되돌리기");
        back.type = "button";
        back.onclick = () => act("undo");
        end.append(back);
      }
      foot.append(end);
    };
    draw(view, latest);
    return { node, draw };
  }

  function message(one, latest) {
    const item = el("li", one.who);
    if (one.who === "push") item.append(el("small", "", `세탁기 알림 ${one.time}`));
    item.append(el("p", "", one.text));
    if (one.via) item.append(el("small", "", `${one.via}로 말했어요`));
    if (one.asks) {
      const list = el("ul", "asks");
      for (const ask of one.asks) list.append(el("li", "", ask));
      item.append(list);
    }
    const made = one.card ? card(one.card, latest) : null;
    if (made) {
      item.classList.add("wide");
      item.append(made.node);
    }
    return { item, redraw: made?.draw };
  }

  // 눌러서 보내는 말 ------------------------------------------------------------
  function chip(text, after) {
    const button = el("button", "", text);
    button.type = "button";
    button.onclick = () => { say(text); after?.(); };
    return button;
  }

  function ideaList(ideas, after) {
    const list = el("ul", "ideas");
    for (const text of ideas) {
      const row = el("li");
      row.append(chip(text, after));
      list.append(row);
    }
    return list;
  }

  // 대화가 시작된 뒤에는 선반의 단추 뒤에 넣어 두고, 누르면 선반 안에서 펼친다
  function drawer(ideas) {
    const toggle = el("button", "more");
    toggle.type = "button";
    const open = (on) => {
      toggle.textContent = on ? "말해 볼 것 닫기" : `말해 볼 것 ${ideas.length}개`;
      toggle.setAttribute("aria-expanded", String(on));
      list.hidden = !on;
      chips.classList.toggle("open", on);
    };
    const fold = () => { open(false); toggle.focus(); }; // 접히는 목록 안에 초점을 두고 사라지지 않게 여는 단추로 돌려보낸다
    const list = ideaList(ideas, fold);
    toggle.onclick = () => open(list.hidden);
    chips.onkeydown = (event) => { if (event.key === "Escape" && !list.hidden) fold(); };
    open(false);
    return [toggle, list];
  }

  // 첫 화면에서는 인사말 아래에 바로 보여 준다. 다섯을 넘으면 넷만 먼저 보여 준다
  function opener(ideas) {
    const item = el("li", "starts wide");
    const list = ideaList(ideas);
    item.append(el("small", "", "말해 볼 것"), list);
    if (ideas.length <= 5) return item;
    list.tabIndex = -1;
    const rest = [...list.children].slice(4);
    for (const row of rest) row.hidden = true;
    const more = el("button", "more", `나머지 ${rest.length}개 더 보기`);
    more.type = "button";
    more.onclick = () => {
      for (const row of rest) row.hidden = false;
      more.remove();
      const next = rest[0].firstChild;
      (next.disabled ? list : next).focus(); // 기다리는 중이면 단추가 꺼져 있어 초점을 받지 못한다
    };
    item.append(more);
    return item;
  }

  function shelve() {
    const quick = data.quick ?? data.chips.length; // chips의 앞에서 몇 개가 지금 바로 되는 말인가. 알려 주지 않으면 모두 그렇다고 본다
    const asking = data.status === "되묻는 중";
    const opening = data.messages.length === 1; // 인사말뿐인 첫 화면
    const key = JSON.stringify([data.chips, quick, asking, opening]);
    if (key === shelved) return; // 그대로면 다시 그리지 않는다. 펼쳐 둔 목록과 초점이 그대로 남는다
    shelved = key;
    const ideas = data.chips.slice(quick);
    starts?.remove();
    starts = ideas.length && opening ? opener(ideas) : null;
    if (starts) shown.get(data.messages[0].id).item.after(starts);
    chips.onkeydown = null;
    chips.classList.remove("open");
    chips.replaceChildren(...data.chips.slice(0, quick).map((text) => chip(text)));
    if (ideas.length && !opening) chips.append(...drawer(ideas));
    if (asking) chips.append(chip("그만둘래요")); // 되묻는 중에 그만두는 길. 파이썬이 이 말을 알아듣는다
  }

  // 새 카드는 머리부터 보이게 맞춘다. scrollIntoView는 Streamlit 페이지까지 움직여서 쓰지 않는다
  function settle({ item, redraw }) {
    if (!redraw) return down();
    log.scrollTop += item.getBoundingClientRect().top - log.getBoundingClientRect().top - 8;
  }

  function receive(next) {
    const first = !data;
    const turned = data && data.turn !== next.turn;
    const answered = turned && waiting.length > 0;
    const near = atEnd();
    data = next;
    if (first || turned) clear();
    const about = data.messages.findLast((one) => one.card)?.card;
    const fixed = about?.fix && about.state === data.status ? FIX_STATES[data.status] : undefined;
    state.textContent = fixed ?? STATES[data.status] ?? data.status;
    state.toggleAttribute("data-yours", YOURS.includes(data.status));
    note.textContent = data.note;
    const lastInstalled = data.messages.findLast((one) => one.card?.state === "설치됨")?.id;
    const fresh = [];
    for (const one of data.messages) {
      const old = shown.get(one.id);
      if (old) {
        old.redraw?.(one.card, one.id === lastInstalled);
        continue;
      }
      const made = message(one, one.id === lastInstalled);
      shown.set(one.id, made);
      log.insertBefore(made.item, waiting[0] ?? null);
      fresh.push(made);
    }
    shelve();
    busy(waiting.length > 0);
    if (first && starts) log.scrollTop = 0; // 첫 화면은 인사말부터 읽는다
    else if (fresh.length && (first || answered || near)) settle(fresh.at(-1));
    if (first) return;
    // 자리를 맞춘 뒤에 붙인다(움직이는 중에 재면 어긋난다). 내 말은 보낼 때 이미 그려 두었으므로 다시 떠오르게 하지 않는다
    for (const { item } of fresh) if (!item.classList.contains("me")) item.classList.add("new");
  }

  function dispose() {
    clearInterval(waitClock);
    globalThis.washer3d?.think?.(false);
    hush();
    phone.remove();
  }

  return api;
}
