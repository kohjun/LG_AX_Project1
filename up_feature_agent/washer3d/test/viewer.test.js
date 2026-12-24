// 화면 없이도 볼 수 있는 것들: 무엇이 눌리나, 무엇이 누름인가, 남은 시간, 빨래의 자리, 발밑 그림자, 상표.
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { test } from "node:test";
import * as THREE from "three";
import { acceleratedRaycast, MeshBVH } from "three-mesh-bvh";
import { makeLaundry } from "../src/laundry.js";
import { makeLogo, printLogo } from "../src/panel.js";
import { buttonAt, BUTTONS, DIAL, DISPLAY, FACE, LOGO, SIZE, STEPS } from "../src/parts.js";
import { Player } from "../src/player.js";
import { lifting, makeShade, makeTap, pointed, timeLeft } from "../src/viewer.js";
import { buildWasher } from "../src/washer.js";

// 무엇이 눌리나 -----------------------------------------------------------------
const washer = buildWasher();
washer.root.scale.setScalar(0.001); // 화면과 같이 m로 놓는다
washer.root.updateMatrixWorld(true);
washer.root.traverse((mesh) => { // 줄을 수만 번 쏘므로 빨리 찾게 해 둔다. 맞는 자리는 그대로다
  if (!mesh.isMesh) return;
  mesh.geometry.boundsTree = new MeshBVH(mesh.geometry);
  mesh.raycast = acceleratedRaycast;
});
const ray = new THREE.Raycaster();
/** 눈(m)에서 세탁기의 한 점(mm)을 본다 */
function aim(eye, spot) {
  const from = new THREE.Vector3(...eye);
  ray.set(from, new THREE.Vector3(...spot).multiplyScalar(0.001).sub(from).normalize());
}
/** 그 줄에서 눈에 보이는 것. 맨 앞의 부품과 그 자리의 z(mm) */
function seen() {
  const hit = ray.intersectObjects(washer.root.children, true).find((one) => one.object.material.visible && one.object.userData.part);
  return hit ? { part: hit.object.userData.part, z: hit.point.z * 1000 } : { part: null, z: -Infinity };
}
const LOOK = [0.052, 0.9, 0.36]; // '조작판 크게'에서 보는 점
/** 조작판을 옆으로 side도, 위로 up도 돌아가서 보는 눈 */
function eye(side, up = 5) {
  const [a, b] = [THREE.MathUtils.degToRad(side), THREE.MathUtils.degToRad(up)];
  return [LOOK[0] + Math.sin(a) * Math.cos(b) * 1.088, LOOK[1] + Math.sin(b) * 1.088, LOOK[2] + Math.cos(a) * Math.cos(b) * 1.088];
}
const EYES = [[0.78, 0.98, 2.75], eye(0), eye(30), eye(-30), eye(45), eye(-45), eye(60), eye(-60), eye(0, 55), eye(-45, 40)];
const press = (found) => found?.press ?? null;
const id = (found) => found?.id ?? null; // 부품을 통째로 견주면 틀렸을 때 다른 점을 적느라 몇 분이 걸린다

test("단추마다 누르는 자리가 따로 있고, 표시창과 다이얼을 덮지 않는다", () => {
  for (const [name, , x, y] of BUTTONS) {
    assert.equal(buttonAt(x, y), name);
    assert.equal(buttonAt(x, y + 13.5), name, `${name}의 이름 글자`);
    assert.equal(buttonAt(x + 20, y - 15), name, `${name}의 귀퉁이`);
    for (const [other, , ox, oy] of BUTTONS) assert.ok(other === name || Math.abs(x - ox) > 41 || Math.abs(y - oy) > 37, `${name}과 ${other}가 겹친다`);
  }
  for (let x = DISPLAY[0]; x <= DISPLAY[0] + DISPLAY[2]; x += 2) for (let y = DISPLAY[1]; y <= DISPLAY[1] + DISPLAY[3]; y += 2) assert.equal(buttonAt(x, y), null, `표시창 ${x}, ${y}`);
  for (let turn = 0; turn < 360; turn += 5) {
    const [x, y] = [DIAL[0] + Math.cos(THREE.MathUtils.degToRad(turn)) * (DIAL[2] + 2), DIAL[1] + Math.sin(THREE.MathUtils.degToRad(turn)) * (DIAL[2] + 2)];
    assert.equal(buttonAt(x, y), null, `다이얼 둘레 ${turn}도`);
  }
  assert.equal(buttonAt(247, 893), null, "탈수와 내 기능 사이");
  assert.equal(buttonAt(314, 915.5), null, "시작/멈춤과 전원 사이");
});

test("비스듬히 봐도 눈에 보이는 단추의 앞면을 누르면 그 단추가 눌린다", () => {
  for (const from of EYES) {
    let shown = 0;
    for (const [name, , x, y] of BUTTONS) {
      for (let i = 0; i <= 8; i++) for (let j = 0; j <= 4; j++) {
        aim(from, [x - 14 + (28 * i) / 8, y - 7.5 + (15 * j) / 4, 368]);
        if (seen().part?.id !== `button-${name}`) continue; // 옆 단추에 가려 보이지 않는 점
        shown += 1;
        assert.equal(press(pointed(ray, washer)), name, `눈 ${from.map((v) => v.toFixed(2))}에서 ${name}의 ${i}, ${j}`);
      }
    }
    assert.ok(shown > 150, `눈 ${from.map((v) => v.toFixed(2))}에서 보이는 점이 ${shown}개뿐이다`);
  }
  // 검토에서 다른 단추가 눌리던 자리
  aim(eye(-45), [314 - 8, 893, 368]);
  assert.equal(press(pointed(ray, washer)), "start", "옆으로 45도, 시작/멈춤 가운데에서 왼쪽 8mm");
  aim(eye(-45), [314 - 8, 932, 368]);
  assert.equal(press(pointed(ray, washer)), "power", "옆으로 45도, 전원 가운데에서 왼쪽 8mm");
  aim(eye(0, 55), [314, 893 + 3, 368]);
  assert.equal(press(pointed(ray, washer)), "start", "위에서 55도, 시작/멈춤 가운데에서 3mm 위");
});

test("조작판 앞면 어디를 눌러도, 가리는 것이 없을 때만 그 자리의 단추가 눌린다", () => {
  let pressed = 0;
  for (const from of EYES) {
    for (let x = -340; x <= 340; x += 7) for (let y = 858; y <= 968; y += 7) {
      aim(from, [x, y, FACE]);
      const front = seen();
      const got = pointed(ray, washer);
      const open = front.part?.kind !== "button" && front.z <= FACE + 0.5; // 조작판 앞면까지 아무것도 가리지 않았다
      const wanted = open && buttonAt(x, y) ? `button-${buttonAt(x, y)}` : id(front.part);
      assert.equal(id(got), wanted, `눈 ${from.map((v) => v.toFixed(2))}에서 ${x}, ${y}: 보이는 것 ${id(front.part)}`);
      if (got?.kind === "button") pressed += 1;
    }
  }
  assert.ok(pressed > 1500, `단추가 눌린 점이 ${pressed}개뿐이다`);
});

test("단추 위의 이름과 단추 둘레의 틈을 눌러도 그 단추가 눌린다", () => {
  for (const [name, , x, y] of BUTTONS) {
    for (const [dx, dy, where] of [[0, 13.5, "이름 글자"], [17.2, 0, "오른쪽 틈"], [-17.2, 0, "왼쪽 틈"], [0, 10.3, "위쪽 틈"], [20, 21, "귀퉁이"]]) {
      aim([(x + dx) / 1000, (y + dy) / 1000, 1.5], [x + dx, y + dy, FACE]);
      assert.notEqual(seen().part?.id, `button-${name}`, `${name}의 ${where}에서는 단추가 아닌 것이 보여야 시험이 된다`);
      assert.equal(press(pointed(ray, washer)), name, `${name}의 ${where}`);
    }
  }
  aim([0.247, 0.893, 1.5], [247, 893, FACE]);
  assert.equal(id(pointed(ray, washer)), "panel", "두 단추 사이의 조작판");
});

test("뒤나 위에서 겉판을 누르면 단추가 아니라 그 겉판이 잡힌다", () => {
  const behind = [0.4, 1.0, -2.6];
  const above = [0.3, 3.2, 0.6];
  for (const [, , x, y] of BUTTONS) {
    aim(behind, [x, y + 3, -373]);
    assert.equal(id(seen().part), "back", "뒤에서 단추 바로 뒤쪽을 볼 때 보이는 것");
    assert.equal(id(pointed(ray, washer)), "back");
    aim(above, [x, 990, 300]);
    assert.equal(id(pointed(ray, washer)), "top");
  }
  for (const from of [behind, above, [-2.4, 0.6, -1.2]]) {
    for (let x = -330; x <= 330; x += 30) for (let y = 70; y <= 980; y += 30) {
      aim(from, [x, y, from === above ? 0 : -373]);
      const got = pointed(ray, washer);
      assert.equal(id(got), id(seen().part), `눈 ${from}에서 ${x}, ${y}`);
      assert.notEqual(got?.kind, "button", `눈 ${from}에서 ${x}, ${y}`);
    }
  }
});

test("조립이 덜 됐거나 겉판이 비칠 때는 눈에 보이는 부품만 잡힌다", () => {
  const [, , x, y] = BUTTONS.find(([name]) => name === "power");
  aim([x / 1000, (y + 13.5) / 1000, 1.5], [x, y + 13.5, FACE]);
  assert.equal(id(pointed(ray, washer, { touch: false })), "panel");
  const through = pointed(ray, washer, { touch: false, see: (mesh) => mesh.userData.part.id !== "panel" });
  assert.ok(through && through.id !== "panel" && through.kind !== "button", id(through));
});

// 무엇이 누름인가 ---------------------------------------------------------------
const pointer = (x, y, more = {}) => ({ clientX: x, clientY: y, pointerId: 1, button: 0, isPrimary: true, ...more });

test("왼쪽 단추나 한 손가락으로 톡 누른 것만 누름이다", () => {
  const tap = makeTap();
  tap.down(pointer(100, 100));
  assert.equal(tap.up(pointer(103, 104)), true, "5px 안에서 뗌");
  assert.equal(tap.up(pointer(103, 104)), false, "한 번 누른 것은 한 번만 친다");
  tap.down(pointer(100, 100));
  assert.equal(tap.up(pointer(160, 100)), false, "끌어 돌리기");
  for (const button of [1, 2]) {
    tap.down(pointer(100, 100, { button }));
    assert.equal(tap.up(pointer(100, 100, { button })), false, `마우스 단추 ${button}`);
  }
  tap.down(pointer(100, 100));
  tap.cancel();
  assert.equal(tap.up(pointer(100, 100)), false, "브라우저가 거둬 간 누름");
});

test("두 손가락으로 벌리거나 오므린 것은 누름이 아니다", () => {
  const tap = makeTap();
  const first = { pointerId: 21, pointerType: "touch" };
  const second = { pointerId: 22, pointerType: "touch", isPrimary: false };
  tap.down(pointer(80, 80, first)); // 첫 손가락은 빈 곳에
  tap.down(pointer(400, 300, second)); // 둘째 손가락은 문 위에
  assert.equal(tap.up(pointer(40, 40, first)), false, "움직인 첫 손가락");
  assert.equal(tap.up(pointer(400, 300, second)), false, "문 위에 가만히 있던 둘째 손가락");
  tap.down(pointer(80, 80, first));
  assert.equal(tap.up(pointer(80, 80, { pointerId: 22 })), false, "다른 손가락이 뗀 것");
  assert.equal(tap.up(pointer(80, 80, first)), true, "댄 손가락이 뗀 것");
});

// 남은 시간 ---------------------------------------------------------------------
const step = (start, end, action, state) => ({ start, end, action, state });
const NORMAL = {
  id: 1, version: 1, from: 0, playing: true, hour: 22, total: 92, state: "END", notes: [],
  steps: [step(0, 60, "wash", "RUNNING"), step(60, 84, "rinse", "RINSING"), step(84, 92, "spin", "SPINNING")],
};
const PAUSED = { ...NORMAL, version: 2, from: 18, playing: false, total: 18, state: "PAUSE", steps: [step(0, 18, "wash", "RUNNING")] }; // 멈춘 소식은 total이 멈춘 분이다

test("도중에 멈춰도 남은 시간은 멈추기 전에 받은 전체 분으로 센다", () => {
  const player = new Player();
  assert.equal(timeLeft(player, null), null, "시작 전에는 시각을 보인다");
  player.load(NORMAL);
  const full = { id: NORMAL.id, total: NORMAL.total };
  while (player.minute < 18) player.tick(1 / 60);
  assert.equal(timeLeft(player, full), 92 - player.minute);
  player.load(PAUSED);
  assert.equal(player.state(), "PAUSE");
  assert.equal(timeLeft(player, full), 74, "0이 아니라 멈추기 전과 같은 1시간 14분");
  assert.equal(timeLeft(player, null), null, "멈춘 채로 화면을 새로 열면 전체 분을 모른다. 0:00이 아니라 시각을 보인다");
  assert.equal(timeLeft(player, { id: 7, total: 40 }), null, "다른 세탁에서 받은 전체 분은 쓰지 않는다");
  player.load({ ...NORMAL, version: 3, from: 18 });
  assert.equal(timeLeft(player, full), 74);
  player.skip();
  player.tick(1 / 60);
  assert.equal(timeLeft(player, full), null, "끝나면 시각을 보인다");
});

// 빨래 --------------------------------------------------------------------------
const spots = (laundry) => laundry.group.children.map((item) => [item.position.x, item.position.y, item.position.z, item.rotation.x, item.rotation.y, item.rotation.z]);
/** 자리와 기울기가 같은가. 0과 -0은 같은 것으로 친다 */
const same = (got, wanted, why) => assert.ok(got.every((spot, i) => spot.every((value, j) => Math.abs(value - wanted[i][j]) < 1e-9)), `${why}: ${JSON.stringify(got)}`);

test("드럼이 서면 빨래는 바닥에 쌓이고, 느려지는 동안 그 자리로 이어져 내려온다", () => {
  const laundry = makeLaundry();
  laundry.rest();
  const floor = spots(laundry);
  for (const [x, y] of floor) {
    assert.ok(y <= -90, `바닥이 아니다: ${x}, ${y}`);
    assert.ok(Math.hypot(x, y) <= 268, `드럼 밖이다: ${x}, ${y}`);
  }
  let lifted = 0;
  for (let phase = 0; phase < 1; phase += 0.05) {
    for (const way of [1, -1]) {
      laundry.move(phase, phase * 6, 0, way);
      const turning = spots(laundry);
      lifted += turning.filter(([, y]) => y > 0).length;
      laundry.move(phase, phase * 6, 0, way, 1);
      same(spots(laundry), turning, "다 들린 것이 기본이다");
      laundry.move(phase, phase * 6, 0, way, 0);
      same(spots(laundry), floor, "들지 못하면 쌓인 그대로다");
      laundry.move(phase, phase * 6, 0, way, 0.01); // 드럼이 서기 바로 전
      spots(laundry).forEach(([x, y], i) => assert.ok(Math.hypot(x - floor[i][0], y - floor[i][1]) < 5, `서는 순간 ${i}번째가 튄다`));
      for (const lift of [0.25, 0.5, 0.75]) {
        laundry.move(phase, phase * 6, 0.4, way, lift);
        for (const [x, y] of spots(laundry)) assert.ok(Math.hypot(x, y) <= 213, `드럼 밖이다: ${x}, ${y}`);
      }
    }
  }
  assert.ok(lifted > 0, "도는 동안에는 축보다 위로 올라가는 빨래가 있다");
});

test("드럼을 세우면 빨래를 들어 올린 정도가 0까지 내려오고, 돌리면 1까지 올라간다", () => {
  const FRAME = 1 / 60;
  /** 2초 동안 장면마다 따라가 본다. 끝난 값과 한 장면에 가장 많이 바뀐 양 */
  function follow(lift, target, turnSpeed) {
    let most = 0;
    for (let i = 0; i < 120; i++) {
      const next = lifting(lift, target, turnSpeed, FRAME);
      most = Math.max(most, Math.abs(next - lift));
      lift = next;
    }
    return [lift, most];
  }
  for (const speed of [0, 1.9, -1.9]) {
    const [end, most] = follow(1, 0, speed);
    assert.equal(end, 0, `드럼을 세웠다(${speed}). 0에 닿아야 빨래를 바닥에 내려놓는다`);
    assert.ok(most < 0.07, `한 장면에 ${most}만큼 내려앉으면 튄다`);
  }
  for (const speed of [15.9, -4.2]) assert.equal(follow(1, 0, speed)[0], 1, `세웠어도 아직 빨리 돈다(${speed})`);
  for (const target of [4.2, -4.2, 15.9, 2.4]) {
    const [end, most] = follow(0, target, 0);
    assert.equal(end, 1, `드럼을 돌린다(${target})`);
    assert.ok(most < 0.07, `한 장면에 ${most}만큼 들리면 튄다`);
  }
  assert.equal(follow(1, 4.2, 0)[0], 1, "돌리는 쪽을 바꾸느라 속도가 0을 지나도 들린 그대로다");
  assert.equal(follow(0, 0, 0)[0], 0, "서 있으면 쌓인 그대로다");
  assert.equal(lifting(1, 0, 0, 5), 0, "화면이 오래 멈췄다 돌아와도 0 아래로 내려가지 않는다");
  assert.equal(lifting(0, 4.2, 0, 5), 1, "1 위로 올라가지도 않는다");
});

// 발밑 그림자 --------------------------------------------------------------------
test("발밑 그림자는 세탁기가 선 자리에서 가장 짙고, 판의 가장자리에 닿기 전에 사라진다", () => {
  const shade = makeShade();
  const { data, width: cells } = shade.material.map.image;
  const dark = (col, row) => data[(row * cells + col) * 4 + 3];
  for (let i = 0; i < cells; i++) {
    for (const [col, row] of [[i, 0], [i, cells - 1], [0, i], [cells - 1, i]]) assert.equal(dark(col, row), 0, `가장자리 ${col}, ${row}가 비어 있지 않으면 판의 네모가 보인다`);
  }
  const middle = dark(cells / 2, cells / 2);
  assert.ok(middle > 40 && middle < 128, `가운데 ${middle}`);
  for (let row = 0; row < cells; row++) for (let col = 0; col < cells; col++) {
    assert.ok(dark(col, row) <= middle, "선 자리보다 짙은 곳은 없다");
    if (col < cells / 2 - 1) assert.ok(dark(col, row) <= dark(col + 1, row), `${col}, ${row}: 밖으로 갈수록 옅어진다`);
    if (row < cells / 2 - 1) assert.ok(dark(col, row) <= dark(col, row + 1), `${col}, ${row}: 밖으로 갈수록 옅어진다`);
    assert.equal(data[(row * cells + col) * 4] + data[(row * cells + col) * 4 + 1] + data[(row * cells + col) * 4 + 2], 0, "검정에 비침만 다르다");
  }
  const { width, height } = shade.geometry.parameters; // 바닥에 누운 판 (m)
  assert.ok(width > SIZE.width / 1000 && width < SIZE.width / 1000 + 0.5 && height > 0.74 && height < 0.74 + 0.5, `판 ${width} x ${height}`);
  assert.equal(shade.rotation.x, -Math.PI / 2);
  assert.equal(shade.position.y, 0);
  assert.equal(shade.material.depthWrite, false);
  ray.set(new THREE.Vector3(0.6, 2, 0.6), new THREE.Vector3(0, -1, 0));
  assert.deepEqual(ray.intersectObject(shade), [], "그림자는 눌리지 않는다");
});

// 상표 --------------------------------------------------------------------------
const OFFICIAL = [2081, 1127]; // LG가 공개한 그림의 크기. 둘레의 빈 자리까지 들어 있다
const picture = (width, height) => new THREE.Texture({ width, height });
/** 그림을 바로 읽어 준 것으로 치는 가짜 읽기 */
const readNow = (size) => (url, loaded) => loaded(picture(...size));
const meshes = (object) => { let count = 0; object.traverse((one) => { count += one.isMesh ? 1 : 0; }); return count; };
const drawerOf = (made) => made.parts.find((part) => part.id === "drawer");

test("상표 그림이 없으면 세제 서랍에 아무것도 붙지 않는다", () => {
  const made = buildWasher();
  const drawer = drawerOf(made).object;
  const [children, all] = [drawer.children.length, meshes(made.root)];
  let called = 0;
  printLogo(drawer, "", () => { called += 1; }, () => { called += 1; });
  assert.equal(called, 0, "그림을 읽으려 하지도 않는다");
  assert.equal(drawer.children.length, children);
  assert.equal(meshes(made.root), all, "빈 네모나 글자도 더하지 않는다");
});

test("상표는 부품이 아니다. 부품 103개와 조립 12단계는 그대로이고, 세제 서랍에 붙어 함께 움직인다", () => {
  const made = buildWasher();
  const part = drawerOf(made);
  const before = meshes(made.root);
  let logo = null;
  printLogo(part.object, "data:image/png;base64,", (mesh) => { logo = mesh; }, readNow(OFFICIAL));
  assert.equal(made.parts.length, 103);
  assert.equal(STEPS.length, 12);
  assert.equal(meshes(made.root), before + 1, "그림 한 장만 더한다");
  assert.equal(logo.parent, part.object);
  assert.equal(logo.userData.part, undefined);
  assert.ok(made.parts.every((one) => one.object !== logo));
  const where = () => { made.root.updateMatrixWorld(true); return logo.getWorldPosition(new THREE.Vector3()).toArray(); };
  made.assemble(1);
  assert.deepEqual(where(), [LOGO[0], LOGO[1], 366.4]);
  made.assemble(0);
  assert.deepEqual(where(), [LOGO[0] + part.pull[0], LOGO[1] + part.pull[1], 366.4 + part.pull[2]], "부품을 펼치면 서랍을 따라간다");
  made.assemble(1);
  part.object.position.z += 190; // 서랍을 열었다
  assert.deepEqual(where(), [LOGO[0], LOGO[1], 556.4]);
});

test("상표는 그림의 비율 그대로 반듯하게 놓이고, 둘레에 높이의 절반 넘게 비어 있다", () => {
  const made = buildWasher();
  const [, front, handle] = drawerOf(made).object.children; // 서랍 통, 어두운 앞판, 손잡이
  const frontBox = new THREE.Box3().setFromObject(front);
  const handleBox = new THREE.Box3().setFromObject(handle);
  assert.equal(front.material, made.materials.dark, "어두운 면에 쓰는 그림이다");
  for (const [width, height] of [OFFICIAL, [460, 200], [500, 500], [1200, 200], [300, 900]]) {
    const logo = makeLogo(picture(width, height));
    const { width: wide, height: high } = logo.geometry.parameters;
    assert.ok(Math.abs(wide / high - width / height) < 1e-9, `${width} x ${height}: 늘이거나 줄이지 않는다`);
    assert.ok(wide <= LOGO[2] + 1e-9 && high <= LOGO[3] + 1e-9, `${width} x ${height}: 자리 ${LOGO[2]} x ${LOGO[3]}을 넘지 않는다`);
    assert.ok(Math.abs(wide - LOGO[2]) < 1e-9 || Math.abs(high - LOGO[3]) < 1e-9, "자리에 들어가는 가장 큰 크기다");
    assert.deepEqual([logo.rotation.x, logo.rotation.y, logo.rotation.z, ...logo.scale.toArray()], [0, 0, 0, 1, 1, 1], "기울이지 않는다");
    const [left, right, low, top] = [logo.position.x - wide / 2, logo.position.x + wide / 2, logo.position.y - high / 2, logo.position.y + high / 2];
    const room = { 왼쪽: left - frontBox.min.x, 오른쪽: frontBox.max.x - right, 위: frontBox.max.y - top, "아래(손잡이까지)": low - handleBox.max.y };
    for (const [side, gap] of Object.entries(room)) assert.ok(gap >= high / 2, `${width} x ${height}: ${side}의 빈 자리 ${gap.toFixed(1)}mm가 높이 ${high.toFixed(1)}mm의 절반보다 좁다`);
    assert.ok(logo.position.z > frontBox.max.z && logo.position.z - frontBox.max.z < 1, "앞판의 앞면에 붙어 있다");
  }
});

test("상표는 빛을 받지 않고 물들지 않으며 그림자를 지지 않는다", () => {
  const texture = picture(...OFFICIAL);
  const logo = makeLogo(texture);
  assert.ok(logo.material.isMeshBasicMaterial, "빛을 받지 않는 재질");
  assert.equal(logo.material.map, texture);
  assert.equal(logo.material.color.getHexString(), "ffffff", "색을 곱하지 않는다");
  assert.equal(logo.material.opacity, 1);
  assert.equal(logo.material.toneMapped, false, "톤 매핑이 빨강을 탁하게 하지 않는다");
  assert.equal(texture.colorSpace, THREE.SRGBColorSpace);
  assert.equal(logo.castShadow || logo.receiveShadow, false);
});

test("상표를 눌러도 그 뒤의 세제 서랍이 잡힌다", () => {
  const made = buildWasher();
  made.root.scale.setScalar(0.001);
  printLogo(drawerOf(made).object, "data:image/png;base64,", () => {}, readNow(OFFICIAL));
  made.root.updateMatrixWorld(true);
  for (const from of [[0.78, 0.98, 2.75], eye(0), eye(-30)]) {
    aim(from, [LOGO[0], LOGO[1], 366.4]);
    assert.equal(id(pointed(ray, made)), "drawer", `눈 ${from.map((v) => v.toFixed(2))}`);
  }
});

test("dist에 묶인 상표는 assets 폴더의 그림 그대로다. 그림이 없으면 dist에도 없다", (t) => {
  const here = (path) => new URL(path, import.meta.url);
  if (!existsSync(here("../dist/washer3d.js"))) return t.skip("아직 묶지 않았다");
  const logo = existsSync(here("../assets/lg_logo_on_dark.png")) ? readFileSync(here("../assets/lg_logo_on_dark.png")).toString("base64") : "";
  for (const name of ["washer3d.js", "washer3d.html"]) {
    const bundle = readFileSync(here(`../dist/${name}`), "utf8");
    const held = bundle.match(/data:image\/png;base64,([A-Za-z0-9+/=]*)/)?.[1] ?? "";
    assert.ok(held === logo, `dist/${name}의 상표가 assets/lg_logo_on_dark.png와 다르다(${held.length}자, 파일 ${logo.length}자). npm run build를 다시 한다`);
  }
});
