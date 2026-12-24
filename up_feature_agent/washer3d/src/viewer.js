import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { makeLaundry, makeWater } from "./laundry.js";
import { clock, makeDisplay, makeLabels, makeMark, printLogo } from "./panel.js";
import { buttonAt, BUTTONS, DIAL, FACE, SIZE, STEPS } from "./parts.js";
import { Player } from "./player.js";
import { canListen, listen, speak, WHY } from "./speech.js";
import { buildWasher } from "./washer.js";

// fit: 무대가 이 비율(너비/높이)보다 좁으면 그만큼 물러서서 옆이 잘리지 않게 한다. 적지 않으면 0.95
const VIEWS = {
  whole: { name: "완성한 세탁기", eye: [0.78, 0.98, 2.75], look: [0, 0.5, 0.05] },
  panel: { name: "조작판 크게", eye: [0.052, 0.995, 1.444], look: [0.052, 0.9, 0.36], fit: 1.056 }, // 세제 서랍의 상표부터 시작/멈춤 단추까지 담는다
  inside: { name: "속 보기", eye: [1.45, 1.05, 2.15], look: [0, 0.5, 0] },
  parts: { name: "부품 펼치기", eye: [5.5, 2.7, 4.5], look: [0, 0.48, 0.9] },
};
const WATER = { wash: 190, rinse: 215 };
const BUILD_SECONDS = 20;
const LIFT = 2; // 세우는 중이어도 드럼이 이보다 빨리 도는 동안에는(rad/s) 빨래가 들려 있다
const calm = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const LOGO_URL = typeof LOGO_ON_DARK === "string" ? LOGO_ON_DARK : ""; // 어두운 면에 쓰는 상표 그림(data URL). build.mjs가 assets 폴더에서 찾아 적어 넣는다. 그림이 없으면 빈 글이다

/** WebGL을 쓸 수 없을 때 renderer 자리에 서는 것. 그리지는 않고 시간만 흘린다.
 *  세탁기 화면이 가상 세탁기의 시계라서, 이것마저 서면 휴대폰에서 시작한 세탁이 끝나지 않는다. */
function blind() {
  let turn = 0;
  return {
    domElement: document.createElement("canvas"), shadowMap: {}, info: { render: { calls: 0, triangles: 0 } },
    setPixelRatio() {}, setSize() {}, render() {}, dispose() {},
    setAnimationLoop(loop) {
      cancelAnimationFrame(turn);
      if (!loop) return;
      const step = (time) => { turn = requestAnimationFrame(step); loop(time); };
      turn = requestAnimationFrame(step);
    },
  };
}

/** 줄(ray)이 가리키는 부품. 화면의 그 점에 보이는 것만 친다.
 *  맨 앞에 보이는 것이 단추면 그 단추다. 조작판 앞면까지 아무것도 가리지 않았으면 그 자리를 누르는 자리로 삼은 단추다(touch).
 *  see(mesh)가 거짓인 것은 비쳐 보이는 것으로 치고 지나간다. */
export function pointed(ray, { homes, parts }, { see = () => true, touch = true } = {}) {
  const hit = ray.intersectObjects([homes.body, homes.tub, homes.door], true).find((one) => one.object.userData.part && see(one.object));
  const seen = hit?.object.userData.part ?? null;
  if (!touch || seen?.kind === "button") return seen;
  const inward = new THREE.Matrix4().copy(parts.find((part) => part.id === "panel").object.matrixWorld).invert();
  if (hit && hit.point.clone().applyMatrix4(inward).z > FACE + 0.5) return seen; // 조작판보다 앞에 있는 것이 가렸다
  const line = ray.ray.clone().applyMatrix4(inward);
  const reach = (FACE - line.origin.z) / line.direction.z; // 조작판 앞면까지의 거리. 뒤에서 보면 닿지 않는다
  if (!(line.direction.z < 0 && reach > 0)) return seen;
  const at = line.at(reach, new THREE.Vector3());
  const press = buttonAt(at.x, at.y);
  return press ? parts.find((part) => part.press === press) : seen;
}

/** 톡 누름을 가려낸다. 왼쪽 단추나 한 손가락으로 대고 5px 안에서 뗀 것만 누름이다.
 *  오른쪽 단추와 휠 단추, 두 손가락 벌리기, 끌어 돌리기는 누름이 아니다. */
export function makeTap() {
  let from = null; // 누름 후보 [x, y, pointerId]
  return {
    /** 닿았다. 손가락이 하나 더 닿으면 앞의 후보도 버려진다 */
    down(event) { from = event.isPrimary && event.button === 0 ? [event.clientX, event.clientY, event.pointerId] : null; },
    /** 뗐다. 누름이었으면 true */
    up(event) {
      if (!from || event.pointerId !== from[2]) return false;
      const [x, y] = from;
      from = null;
      return Math.hypot(event.clientX - x, event.clientY - y) <= 5;
    },
    cancel() { from = null; },
  };
}

/** 표시창에 보일 남은 분. 셀 수 없으면 null이고, 그때 표시창은 시각을 보인다.
 *  멈춘 소식의 total은 멈춘 분이라 그것으로 세면 0이 된다. 도는 동안 받아 둔 전체 분(full)으로 센다. */
export function timeLeft(player, full) {
  const state = player.state();
  if (!player.run || state === "END" || state === "INITIAL") return null;
  if (state !== "PAUSE") return player.run.total - player.minute;
  return full?.id === player.run.id ? full.total - player.minute : null;
}

/** now가 delta초 동안 to를 따라간 값 */
const chase = (now, to, rate, delta) => now + (to - now) * Math.min(1, rate * delta);

/** 드럼이 빨래를 들어 올린 정도(0이면 바닥에 쌓인 그대로, 1이면 다 들려 돈다)가 delta초 뒤에 얼마인가.
 *  드럼을 돌리는 중이거나(target) 세웠어도 아직 빨리 돌면 1로, 그 밖에는 0으로 간다. 어느 쪽으로든 튀지 않게 천천히 바뀐다. */
export function lifting(lift, target, turnSpeed, delta) {
  const to = target || Math.abs(turnSpeed) > LIFT ? 1 : 0;
  return Math.abs(lift - to) < 0.004 ? to : chase(lift, to, 4, delta);
}

/** 발밑 그림자. 세탁기가 선 자리에서 밖으로 reach(m)만큼 번지며 옅어지는 얼룩 한 장이다. 가장 짙은 곳이 dark(0~1).
 *  빛이 던지는 그림자를 바닥에 받으면 각진 면이 렌즈 밖까지 뻗는다. 얼룩은 판의 가장자리에서 0이 되어 네모가 보이지 않는다. */
export function makeShade(reach = 0.14, dark = 0.32, cells = 64) {
  const [wide, deep] = [SIZE.width / 1000, 0.74]; // 몸체가 바닥을 덮는 네모. 앞으로 나온 문은 치지 않는다
  const ink = new Uint8Array(cells * cells * 4); // 검정에 비침만 적는다
  for (let row = 0; row < cells; row++) for (let col = 0; col < cells; col++) {
    const x = Math.abs((col + 0.5) / cells - 0.5) * (wide + reach * 2) - wide / 2;
    const z = Math.abs((row + 0.5) / cells - 0.5) * (deep + reach * 2) - deep / 2;
    const near = Math.max(0, 1 - Math.hypot(Math.max(x, 0), Math.max(z, 0)) / reach); // 네모 안이 1, reach만큼 나가면 0
    ink[(row * cells + col) * 4 + 3] = Math.round(255 * dark * near * near);
  }
  const blot = new THREE.DataTexture(ink, cells, cells);
  blot.magFilter = blot.minFilter = THREE.LinearFilter;
  blot.needsUpdate = true;
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(wide + reach * 2, deep + reach * 2), new THREE.MeshBasicMaterial({ map: blot, transparent: true, depthWrite: false, toneMapped: false }));
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.z = -0.005;
  mesh.renderOrder = -1; // 비치는 것들 가운데 맨 먼저 그린다
  mesh.raycast = () => {};
  return mesh;
}

/** host 안에 3D 세탁기를 띄운다. send는 누른 것을 밖(가상 세탁기)에 알리는 함수. */
export function createViewer(host, send) {
  const stage = document.createElement("div");
  stage.className = "stage";
  host.append(stage);

  // WebGL을 쓸 수 없는 브라우저에서는 그리지 않는 것을 끼우고 세탁기 자리에 까닭을 적는다. 고리와 자막, 자판 막대는 그대로 일한다
  const webgl = (() => { try { return new THREE.WebGLRenderer({ antialias: true, alpha: true }); } catch { return null; } })();
  const renderer = webgl ?? blind();
  stage.classList.toggle("bare", !webgl);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  const canvas = renderer.domElement;
  canvas.tabIndex = -1;
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "3D 드럼세탁기. 끌어서 돌려 보고, 버튼과 문을 누를 수 있습니다.");

  // 렌즈: 세탁기 뒤의 원. 흰 바탕 위에서 세탁기를 담는 면이다. 둘레의 고리가 지금 살아 있는 일을 알린다 ------
  const shape = (tag, name) => {
    const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
    if (name) node.setAttribute("class", name);
    return node;
  };
  const lens = document.createElement("div");
  lens.className = "lens";
  lens.setAttribute("aria-hidden", "true"); // 같은 내용은 .say와 .said, 휴대폰 대화가 말로 전한다
  const ring = shape("svg");
  const rim = shape("circle", "rim");
  const arc = shape("circle", "arc");
  arc.setAttribute("pathLength", "1000");
  arc.style.visibility = "hidden"; // 길이를 적기 전의 호는 실선 한 바퀴로 그려진다
  ring.append(rim, arc);
  lens.append(ring);
  stage.append(lens, canvas);
  /** 렌즈의 지름을 무대에 맞춘다. 그림판을 화면 픽셀로 잡아 선 굵기가 그대로 나온다. */
  const fit = (w, h) => {
    const d = Math.round(Math.min(h * 0.82, w * 0.92));
    lens.style.setProperty("--lens", `${d}px`);
    ring.setAttribute("viewBox", `0 0 ${d} ${d}`);
    for (const [circle, inset] of [[rim, 0.75], [arc, 2]]) {
      circle.setAttribute("cx", d / 2);
      circle.setAttribute("cy", d / 2);
      circle.setAttribute("r", d / 2 - inset);
    }
  };

  const scene = new THREE.Scene();
  if (webgl) {
    const pmrem = new THREE.PMREMGenerator(renderer);
    const room = new RoomEnvironment();
    scene.environment = pmrem.fromScene(room, 0.04).texture;
    scene.environmentIntensity = 0.52;
    room.dispose();
    pmrem.dispose();
  }
  const sun = new THREE.DirectionalLight("#fff6e6", 2.5);
  sun.position.set(-1.2, 4.2, 1.6);
  sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048);
  Object.assign(sun.shadow.camera, { left: -1.4, right: 1.4, top: 1.4, bottom: -1.4, near: 0.5, far: 8 });
  sun.shadow.bias = -0.0006;
  sun.shadow.normalBias = 0.004;
  scene.add(sun);

  const washer = buildWasher();
  const { root, homes, parts, materials } = washer;
  root.scale.setScalar(0.001);
  scene.add(root);
  const shade = makeShade();
  scene.add(shade);

  // 조작판의 글자, 단추 위의 그림, 빨래, 물 ------------------------------------
  const find = (id) => parts.find((part) => part.id === id);
  const labels = makeLabels();
  find("panel").object.add(labels.mesh);
  const printed = [labels.mesh]; // 겉판에 찍힌 것. 겉판이 비치는 속 보기에서는 허공에 뜨지 않게 숨긴다
  if (webgl) printLogo(find("drawer").object, LOGO_URL, (logo) => {
    printed.push(logo);
    logo.visible = view !== "inside";
    wake();
  });
  const display = makeDisplay();
  find("display").object.add(display.mesh);
  for (const [press, , x, y] of BUTTONS) {
    const mark = makeMark(press);
    mark.mesh.position.set(x, y, 368.3);
    find(`button-${press}`).object.add(mark.mesh);
  }
  const needle = new THREE.Mesh(new THREE.BoxGeometry(3.4, 14, 1.4), new THREE.MeshBasicMaterial({ color: "#000000" }));
  const dial = find("dial").object;
  const knob = new THREE.Group();
  knob.position.set(DIAL[0], DIAL[1], 379.6);
  needle.position.set(0, 21, 0);
  knob.add(needle);
  dial.add(knob);
  const laundry = makeLaundry();
  const water = makeWater();
  homes.tub.add(laundry.group, water.mesh);
  root.traverse((mesh) => {
    if (!mesh.isMesh || mesh.material.transparent) return;
    mesh.castShadow = mesh.receiveShadow = true;
  });
  const ghost = new THREE.MeshStandardMaterial({ color: "#b8b0a4", transparent: true, opacity: 0.1, side: THREE.DoubleSide, depthWrite: false });

  // 둘레의 글과 단추 ----------------------------------------------------------
  const el = (tag, className, text = "") => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    node.textContent = text;
    return node;
  };
  const views = el("div", "views");
  const viewButtons = Object.entries(VIEWS).map(([id, { name }]) => {
    const button = el("button", "", name);
    button.type = "button";
    button.onclick = () => show(id);
    views.append(button);
    return [id, button];
  });
  const build = el("div", "build");
  const buildPlay = el("button", "", "조립하기");
  buildPlay.type = "button";
  const caption = el("p");
  const slider = el("input");
  Object.assign(slider, { type: "range", min: 0, max: 1000, value: 0 });
  slider.setAttribute("aria-label", "조립 정도");
  build.append(buildPlay, caption, slider);
  const partCard = el("div", "part");
  const phone = el("div", "notes");
  phone.setAttribute("aria-live", "polite");
  const said = el("p", "said");
  said.setAttribute("aria-live", "polite");
  said.hidden = true;
  const skip = el("button", "skip", "끝으로 건너뛰기");
  skip.type = "button";
  const tip = el("p", "tip", "끌면 돌아가요. 버튼과 문은 눌러 볼 수 있어요.");
  tip.setAttribute("aria-hidden", "true"); // canvas의 aria-label이 같은 말을 한다
  const say = el("div", "say");
  say.setAttribute("aria-live", "polite");
  const keys = el("div", "keys"); // 마우스 없이도 본체 단추를 누를 수 있게 한다. 탭 키로 들어오면 보인다
  for (const [press, name] of [["power", "전원"], ["dial", "다음 코스"], ["temp", "온도"], ["rinse", "헹굼"], ["spin", "탈수"], ["mine", "내 기능"], ["start", "시작/멈춤"], ["mic", "세탁기에 말하기"], ["door", "문 열기/닫기"]]) {
    const button = el("button", "", name);
    button.type = "button";
    button.onclick = () => press_(press);
    keys.append(button);
  }
  stage.append(views, partCard, build, skip, tip, phone, said, keys, say);
  partCard.hidden = skip.hidden = build.hidden = tip.hidden = true;
  // 세탁기를 그리지 못할 때 그 자리에 적는 글. 휴대폰 이야기는 휴대폰이 곁에 있을 때만 한다(모형만 여는 쪽에는 없다)
  const usePhone = webgl ? null : el("span", "", "휴대폰 화면에서는 그대로 쓸 수 있어요. 글로 적거나 마이크로 말해 보세요.");
  if (usePhone) {
    const instead = el("p", "instead");
    instead.append(el("b", "", "이 브라우저에서는 3D 세탁기를 그릴 수 없어요."), usePhone);
    usePhone.hidden = true;
    stage.append(instead);
  }

  // 지금 모습 ----------------------------------------------------------------
  const camera = new THREE.PerspectiveCamera(30, 1, 0.05, 40);
  const controls = new OrbitControls(camera, canvas);
  Object.assign(controls, { enableDamping: true, dampingFactor: 0.12, minDistance: 0.6, maxDistance: 9, maxPolarAngle: Math.PI * 0.86, enablePan: false });
  const player = new Player();
  let data = null;
  let full = null; // 도는 동안 받은 전체 분 { id, total }. 멈춘 동안 남은 시간을 세는 데 쓴다
  let view = "whole";
  let built = 1; // 지금 조립된 정도
  let goal = 1;
  let speed = 1 / BUILD_SECONDS;
  let fly = null;
  let door = 0;
  let drawer = 0;
  let drawerGoal = 0;
  let drumAngle = 0;
  let tumble = 0;
  let turnSpeed = 0;
  let stick = 0;
  let lift = 0; // 드럼이 빨래를 들어 올린 정도. 돌리는 동안 1로 가고, 세우면 0으로 내려온다
  let side = 1; // 빨래가 타고 오르는 쪽. 드럼이 마지막으로 돈 쪽이다
  let level = 0;
  let update = null;
  let touched = false; // 캔버스를 한 번 눌러 봤으면 안내 한 줄을 더 띄우지 않는다
  let busy = 30; // 다시 그릴 장면 수
  const pushed = new Map();
  const wake = (frames = 30) => { busy = Math.max(busy, frames); };
  controls.addEventListener("change", () => wake(3));
  controls.addEventListener("start", () => { fly = null; });

  function show(next, { now = false } = {}) {
    view = next;
    for (const [id, button] of viewButtons) button.setAttribute("aria-pressed", String(id === next));
    goal = next === "parts" ? 0 : 1;
    speed = 1 / 1.6;
    build.hidden = next !== "parts";
    partCard.hidden = true;
    const hollow = next === "inside" || next === "parts";
    for (const part of parts) {
      if (!part.shell && part.kind !== "drawer") continue;
      part.object.traverse((mesh) => {
        if (!mesh.isMesh || printed.includes(mesh)) return;
        mesh.userData.real ??= mesh.material;
        mesh.material = hollow && next === "inside" ? ghost : mesh.userData.real;
      });
    }
    for (const mesh of printed) mesh.visible = next !== "inside";
    look(VIEWS[next], now ? 0 : 0.9);
    wake(90);
  }

  function look({ eye, look: target, fit = 0.95 }, time) {
    const far = camera.aspect < fit ? Math.min(2.2, fit / camera.aspect) : 1; // 좁은 화면에서는 물러서서 다 보이게
    const to = new THREE.Vector3(...target);
    const from = new THREE.Vector3(...eye).sub(to).multiplyScalar(far).add(to);
    if (!time || calm()) {
      camera.position.copy(from);
      controls.target.copy(to);
      controls.update();
      return;
    }
    fly = { t: 0, time, eye: [camera.position.clone(), from], look: [controls.target.clone(), to] };
  }

  function press_(name) {
    if (built < 0.999) return void tell("조립이 끝나면 누를 수 있어요.");
    const part = parts.find((one) => one.press === name);
    if (part) pushed.set(part, 1);
    if (name === "drawer") drawerGoal = drawerGoal ? 0 : 1;
    else if (name === "mic") hear();
    else send({ name, minute: player.playing ? Math.floor(player.minute) : null });
    wake(60);
  }

  // 세탁기의 마이크 ---------------------------------------------------------------
  const micParts = [];
  find("button-mic").object.traverse((mesh) => { if (mesh.isMesh && mesh.material === materials.plastic) micParts.push(mesh); });
  const glow = new THREE.MeshStandardMaterial({ color: "#fd312e", emissive: "#fd312e", emissiveIntensity: 0.55, roughness: 0.5 });
  let ear = null;
  let listening = null;
  let saidTimer = 0;
  let thinking = false; // 휴대폰이 AI의 대답을 기다리는 중이라고 알려 왔다
  let work = null; // 세탁기 마이크로 보낸 말. 대답이 올 때까지 표시창과 고리가 기다림을 알린다
  function tell(text, aloud = false) {
    clearTimeout(saidTimer);
    said.textContent = text;
    said.hidden = !text;
    if (text) saidTimer = setTimeout(() => { said.hidden = true; }, Math.min(14000, 4000 + text.length * 90));
    if (text && aloud) speak(text);
  }
  function hear() {
    if (ear) return void ear(); // 한 번 더 누르면 그만 듣고 보낸다
    if (!canListen()) return tell(WHY.unsupported);
    const quiet = () => {
      ear = listening = null;
      for (const mesh of micParts) mesh.material = materials.plastic;
      wake(60);
    };
    listening = { text: "" };
    for (const mesh of micParts) mesh.material = glow;
    tell("");
    const stop = listen({
      heard: (text) => { listening = { text }; wake(); },
      done: (text) => {
        quiet();
        if (!text) return;
        work = { text, since: performance.now(), seconds: 0 }; // 보내기 전에 적는다. 모형만 볼 때는 대답이 send 안에서 바로 온다
        send({ name: "say", text, minute: player.playing ? Math.floor(player.minute) : null, offer: data?.offer ?? null }); // offer: 말할 때 화면에 떠 있던 제안의 번호
        globalThis.upPhone?.fromWasher?.(text);
      },
      failed: (why) => { quiet(); tell(WHY[why]); },
    });
    if (listening) ear = stop; // 시작도 못 하고 끝난 듣기를 듣는 중으로 남기지 않는다. 남기면 다음 누름이 아무 일도 하지 않는다
    wake(60);
  }

  buildPlay.onclick = () => {
    if (goal === 1 && built < 1) return void (goal = built);
    if (built > 0.98) built = 0;
    goal = 1;
    speed = 1 / BUILD_SECONDS;
    wake();
  };
  slider.oninput = () => { built = goal = slider.value / 1000; wake(); };
  skip.onclick = () => { player.skip(); wake(); };

  // 누르기 ------------------------------------------------------------------
  const ray = new THREE.Raycaster();
  const at = new THREE.Vector2();
  const aim = (event) => {
    const box = canvas.getBoundingClientRect();
    at.set(((event.clientX - box.left) / box.width) * 2 - 1, 1 - ((event.clientY - box.top) / box.height) * 2);
    ray.setFromCamera(at, camera);
  };
  const solid = (mesh) => mesh.material !== ghost; // 속 보기에서 비치는 겉판은 지나쳐 그 뒤의 것을 고른다
  function pick(event) {
    aim(event);
    return pointed(ray, washer, { see: solid, touch: built > 0.999 && view !== "inside" });
  }
  const tap = makeTap();
  canvas.addEventListener("pointerdown", (event) => {
    tap.down(event);
    touched = true;
    wake(1);
  });
  canvas.addEventListener("pointercancel", tap.cancel);
  canvas.addEventListener("pointerup", (event) => {
    if (!tap.up(event)) return;
    const part = pick(event);
    if (part?.press && view !== "inside") {
      press_(part.press); // 조립이 덜 됐으면 까닭만 말하고, 아래에서 부품 이름을 보여 준다
      if (built >= 0.999) return;
    }
    if (part?.kind === "display" || part?.kind === "panel") { if (view === "whole") return show("panel"); }
    partCard.hidden = !part;
    if (part) partCard.replaceChildren(el("b", "", part.name), el("span", "", part.role));
  });
  let hover = 0;
  canvas.addEventListener("pointermove", (event) => {
    if (event.buttons || performance.now() - hover < 60) return;
    hover = performance.now();
    canvas.classList.toggle("can", Boolean(pick(event)?.press && built > 0.999));
  });

  // 밖에서 온 소식 --------------------------------------------------------------
  const runKey = (run) => (run ? `${run.id}/${run.version}` : "");
  function receive(next) {
    const before = data;
    data = next;
    thinking = false; // 새 소식이 왔으면 기다리던 대답도 온 것이다
    work = null;
    laundry.count(data.load_kg);
    if (data.run?.playing) full = { id: data.run.id, total: data.run.total };
    if (runKey(data.run) !== runKey(before?.run)) {
      if (data.run) player.load(data.run);
      else { player.run = null; player.playing = false; }
      if (data.run?.playing && view === "parts") show("whole");
    }
    if (data.said && data.said.id !== before?.said?.id && before) tell(data.said.text, data.said.aloud);
    if (data.update && data.update.id !== before?.update?.id) {
      if (before) { update = { ...data.update, t: 0 }; if (view !== "panel") show("panel"); }
    }
    if (!before) {
      show("whole", { now: true });
      if (data.intro && webgl && !calm()) { // 그리지 못할 때는 보여 줄 조립이 없다. 조립하는 동안에는 세탁기의 시간도 서 있다
        show("parts", { now: true });
        built = 0;
        goal = 1;
        speed = 1 / BUILD_SECONDS;
        look(VIEWS.parts, 0);
      }
    }
    wake(60);
  }

  function notify(minute, text) {
    if (text.startsWith("알림: ")) return send({ name: "note", minute }); // 휴대폰으로 가는 알림은 휴대폰 화면이 보여 준다
    const card = el("div");
    card.append(el("small", "", `${clock(player.run.hour, minute)} 세탁기`), text);
    phone.append(card);
    while (phone.children.length > 3) phone.firstChild.remove();
    setTimeout(() => card.remove(), 9000);
  }

  // 한 장면씩 -----------------------------------------------------------------
  function frame(delta) {
    if (built !== goal) {
      const way = Math.sign(goal - built);
      built = way > 0 ? Math.min(goal, built + speed * delta) : Math.max(goal, built - speed * delta);
      if (built === 1 && view === "parts" && speed < 0.1) setTimeout(() => { if (built === 1 && view === "parts") show("whole"); }, 900);
      wake();
    }
    washer.assemble(built);
    const notch = String(Math.round(built * 1000));
    if (slider.value !== notch) slider.value = notch;
    const step = Math.min(STEPS.length - 1, Math.floor(built * STEPS.length));
    const words = built >= 1 ? `다 됐어요. 부품 ${parts.length}개로 조립한 세탁기예요` : built <= 0 ? `부품 ${parts.length}개를 모두 펼쳤어요` : `${step + 1}/${STEPS.length} ${STEPS[step]}`;
    if (caption.textContent !== words) caption.textContent = words;
    const playLabel = goal === 1 && built < 1 ? "잠깐 세우기" : "조립하기"; // '멈춤'은 세탁기를 멈추는 말로만 쓴다
    if (buildPlay.textContent !== playLabel) buildPlay.textContent = playLabel;
    const whole = built > 0.999;
    shade.material.opacity = built; // 조립된 만큼 짙어진다. 다 펼쳤을 때는 그림자를 드리울 것이 없다
    laundry.group.visible = whole;

    if (fly) {
      fly.t = Math.min(1, fly.t + delta / fly.time);
      const eased = fly.t * fly.t * (3 - 2 * fly.t);
      camera.position.lerpVectors(...fly.eye, eased);
      controls.target.lerpVectors(...fly.look, eased);
      if (fly.t === 1) fly = null;
      wake();
    }
    controls.update();

    // 가상 세탁기가 한 일을 이어서 보여 준다
    if (whole && !update) {
      const { notes, done } = player.tick(delta);
      for (const [minute, text] of notes) notify(minute, text);
      if (done) send({ name: "done", minute: null });
    }
    const now = player.playing ? player.step() : null;
    const action = now?.action;
    if (player.playing || Math.abs(turnSpeed) > 0.02) wake();
    const way = Math.floor(player.minute / 4) % 2 ? -1 : 1;
    const target = !whole ? 0 : action === "spin" ? 5 + now.value / 110 : action === "wash" || action === "rinse" ? way * 4.2 : action === "tumble" ? 2.4 : 0;
    turnSpeed = chase(turnSpeed, target, action === "spin" ? 1.6 : 3, delta);
    if (Math.abs(turnSpeed) < 0.02 && !target) turnSpeed = 0;
    drumAngle += turnSpeed * delta;
    homes.drum.rotation.z = drumAngle;
    stick = chase(stick, action === "spin" || Math.abs(turnSpeed) > 6 ? 1 : 0, 2.5, delta);
    if (turnSpeed) side = Math.sign(turnSpeed);
    lift = lifting(lift, target, turnSpeed, delta);
    if (lift) {
      tumble += Math.min(1, Math.abs(turnSpeed) / 4) * delta * 0.85;
      laundry.move(tumble, drumAngle, stick, side, lift);
      wake(); // 드럼이 선 뒤에도 빨래가 다 내려앉을 때까지 그린다
    } else laundry.rest();
    const shake = calm() ? 0 : Math.min(1, Math.abs(turnSpeed) / 14) * 2.2;
    homes.tub.position.x = Math.sin(drumAngle * 1.7) * shake;
    homes.tub.position.y = 500 + Math.cos(drumAngle * 1.7) * shake * 0.6;
    level = chase(level, whole ? WATER[action] ?? 0 : 0, 1.8, delta);
    if (level > 1) wake();
    water.level(level);

    const doorGoal = data?.door_open && whole ? 1 : 0;
    door = Math.abs(door - doorGoal) < 0.002 ? doorGoal : chase(door, doorGoal, 5, delta);
    homes.door.rotation.y = -door * THREE.MathUtils.degToRad(108);
    drawer = Math.abs(drawer - drawerGoal) < 0.002 ? drawerGoal : chase(drawer, drawerGoal, 6, delta);
    if (door !== doorGoal || drawer !== drawerGoal) wake();
    if (whole) find("drawer").object.position.z += drawer * 190;
    for (const [part, left] of pushed) {
      const next = left - delta * 4;
      if (whole) part.object.position.z -= Math.sin(Math.max(0, next) * Math.PI) * (part.kind === "button" ? 5 : 0);
      if (next <= 0) pushed.delete(part); else pushed.set(part, next);
      wake();
    }
    if (data) {
      const spot = data.panel.courses.findIndex((course) => course.id === data.panel.course);
      const angle = -(spot / Math.max(1, data.panel.courses.length)) * Math.PI * 2;
      knob.rotation.z = chase(knob.rotation.z, angle, 9, delta);
      if (Math.abs(knob.rotation.z - angle) > 0.01) wake();
    }

    if (update) {
      update.t += delta / 2.6;
      wake();
      if (update.t > 1.9) { update = null; send({ name: "updated", minute: null }); }
    }
    const waited = work?.seconds ?? 0; // 세탁기 마이크로 말을 보내고 기다린 초
    if (data) {
      const course = data.panel.courses.find((one) => one.id === data.panel.course);
      const left = timeLeft(player, full);
      display.draw({
        listen: whole && listening, work: whole && work && { text: work.text, seconds: waited },
        power: whole && data.panel.power, course: course?.title ?? "", values: data.panel.values,
        running: left !== null, left: left ?? 0, state: player.state(),
        hour: player.run ? player.run.hour : data.hour, minute: player.run ? player.minute : 0,
        update: update && { ...update, t: undefined, share: Math.round(Math.min(1, update.t) * 100) / 100, done: update.t >= 1 },
      });
      const spoken = `${course?.title ?? ""} ${player.state()}`;
      if (say.dataset.now !== spoken) { say.dataset.now = spoken; say.textContent = `${course?.title}: ${player.playing ? now?.detail ?? "" : "멈춰 있음"}`; }
    }
    const noSkip = !player.playing || !whole;
    if (skip.hidden !== noSkip) skip.hidden = noSkip;
    const noTip = touched || view !== "whole" || built < 1 || player.playing; // 도는 중에는 건너뛰기 단추에 자리를 내준다
    if (tip.hidden !== noTip) tip.hidden = noTip;
    light(waited);
  }

  // 렌즈의 고리 ---------------------------------------------------------------
  let washed = 0; // 세탁이 얼마나 됐나. 멈추면 그 자리에 선다
  const lit = { live: "", dash: "", hidden: true }; // 화면에 적어 둔 값. 바뀔 때만 다시 적는다
  /** 지금 알릴 일과 호의 길이(한 바퀴가 1). 위에 있는 것이 먼저다. 쉴 때는 호를 그대로 두고 흐린다. */
  function alive(waited) {
    if (listening) return ["listen", 1];
    if (thinking || waited >= 3) return ["think", 0.18];
    if (built > 0 && built < 1) return [built === goal ? "held" : "build", built];
    if (player.playing) return ["run", washed];
    if (player.state() === "PAUSE") return ["pause", washed];
    return ["", null];
  }
  /** 고리에 지금의 일을 적는다. frame마다 불리므로 바뀐 것만 적는다. */
  function light(waited) {
    if (player.playing) washed = player.minute / player.run.total || 0;
    const [live, share] = alive(waited);
    if (live !== lit.live) {
      lit.live = live;
      if (live) stage.dataset.live = live;
      else delete stage.dataset.live;
    }
    if (share === null) return;
    const hidden = share < 0.004; // 길이가 0인 호는 둥근 끝이 점으로 남으므로 숨긴다
    if (hidden !== lit.hidden) {
      lit.hidden = hidden;
      arc.style.visibility = hidden ? "hidden" : "visible";
    }
    const dash = `${Math.round(share * 1000)} 1000`;
    if (!hidden && dash !== lit.dash) {
      lit.dash = dash;
      arc.style.strokeDasharray = dash;
    }
  }

  // 크기와 되풀이 ---------------------------------------------------------------
  const size = () => {
    const { clientWidth: w, clientHeight: h } = stage;
    if (!w || !h) return;
    const first = camera.aspect === 1;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    fit(w, h);
    if (first && data) look(VIEWS[view], 0);
    wake();
  };
  const watch = new ResizeObserver(size);
  watch.observe(stage);
  let before = performance.now();
  renderer.setAnimationLoop((time) => {
    const delta = Math.min(0.1, Math.max(0, (time - before) / 1000));
    before = time;
    const waited = work ? Math.floor((performance.now() - work.since) / 1000) : 0;
    if (work && work.seconds !== waited) { // 기다린 초가 바뀔 때만 표시창을 다시 그린다
      work.seconds = waited;
      wake(1);
    }
    if (usePhone && usePhone.hidden === Boolean(globalThis.upPhone)) usePhone.hidden = !globalThis.upPhone; // 휴대폰은 세탁기보다 늦게 뜬다
    if (busy <= 0) return void controls.update();
    busy -= 1;
    frame(delta);
    renderer.render(scene, camera);
  });
  document.fonts?.ready.then(() => wake());
  size();

  return {
    receive,
    /** 휴대폰이 AI의 대답을 기다리기 시작하거나 그만둘 때 부른다. 기다리는 동안 렌즈의 호가 돈다. */
    think(on) {
      thinking = Boolean(on);
      wake();
    },
    /** 시험과 확인용: 지금 무엇을 하고 있나 */
    peek: () => ({ said: said.hidden ? "" : said.textContent, listening: Boolean(listening), view, built, minute: player.minute, state: player.state(), playing: player.playing, door, level, calls: renderer.info.render.calls, triangles: renderer.info.render.triangles }),
    /** 부품이 화면의 어디에 보이나 */
    where(id) {
      const box = new THREE.Box3().setFromObject(find(id).object);
      const point = box.getCenter(new THREE.Vector3()).setZ(box.max.z).project(camera);
      const frameBox = canvas.getBoundingClientRect();
      return [frameBox.left + ((point.x + 1) / 2) * frameBox.width, frameBox.top + ((1 - point.y) / 2) * frameBox.height];
    },
    dispose() {
      renderer.setAnimationLoop(null);
      ear?.();
      clearTimeout(saidTimer);
      watch.disconnect();
      controls.dispose();
      scene.traverse((object) => { object.geometry?.dispose(); });
      for (const material of [...Object.values(materials), ghost, glow]) material.dispose();
      for (const { material } of [shade, ...printed]) { // 그림을 붙인 것은 그림도 치운다. 상표 그림은 크다
        material.map.dispose();
        material.dispose();
      }
      renderer.dispose();
      stage.remove();
    },
  };
}
