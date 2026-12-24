// 세탁기 부품 목록. 부품 하나가 항목 하나다. 길이는 mm.
//
// home: 어디에 달려 있나. body(몸체), tub(매달린 통), drum(도는 드럼), door(문)
// step: 조립 순서(STEPS의 번호), pull: 분해할 때 뽑아내는 방향과 거리, press: 누르면 하는 일
//
// 전체 크기 700 x 990 x 830은 실제 24kg 드럼세탁기의 제품 크기다.
// 안쪽 부품의 치수는 공개된 자료가 없어, 그 크기 안에 들어가도록 정한 가정이다.
import * as THREE from "three";
import { around, bar, bellows, box, circle, coil, hose, perforated, place, rad, rod, roundRect, sector, slab, solid, turn } from "./shapes.js";

export const SIZE = { width: 700, height: 990, depth: 830 };
export const AXIS = 500; // 드럼 축의 높이
export const HINGE = [-262, AXIS, 371]; // 문이 도는 자리

export const STEPS = [
  "바닥판에 발을 끼워요",
  "양옆과 뒤의 몸체를 세워요",
  "드럼을 만들어요",
  "통 뒤쪽에 베어링을 박고 드럼을 끼워요",
  "통 앞쪽을 덮고 균형추를 달아요",
  "통 뒤에 모터를 바로 붙여요",
  "통을 스프링에 매달고 댐퍼로 받쳐요",
  "물이 들어오고 나가는 길을 이어요",
  "기판과 전선을 이어요",
  "앞판을 달고 문 고무를 끼워요",
  "문을 달아요",
  "조작판과 위판, 뒷덮개를 덮어요",
];

const polar = (radius, angle) => [Math.cos(rad(angle)) * radius, Math.sin(rad(angle)) * radius];
const TWO = [["왼쪽", -1], ["오른쪽", 1]];
const FOUR = [["왼쪽 앞", -1, 1], ["오른쪽 앞", 1, 1], ["왼쪽 뒤", -1, -1], ["오른쪽 뒤", 1, -1]];

export const BUTTONS = [
  ["temp", "온도", 226, 932],
  ["rinse", "헹굼", 268, 932],
  ["spin", "탈수", 226, 893],
  ["mine", "내 기능", 268, 893],
  ["power", "전원", 314, 932],
  ["start", "시작/멈춤", 314, 893],
  ["mic", "말하기", -1.5, 893],
];
export const DIAL = [-62, 913, 33];
export const MIC = [-1.5, 936]; // 조작판에 뚫린 마이크 구멍 세 개의 가운데
export const DISPLAY = [24, 884, 170, 66]; // x, y, 너비, 높이
export const FACE = 364; // 조작판 앞면의 z. 단추는 여기서 4mm 나와 있다
export const LOGO = [-205, 922, 80, 43]; // 세제 서랍 앞판에 찍는 상표: 가운데 x, y와 넘지 않을 너비, 높이. 손잡이 위 빈 자리의 가운데이고, 위아래로 높이의 절반이 빈다

/** 조작판 앞면의 점 (x, y)가 어느 단추의 누르는 자리인가. 손가락으로도 누를 수 있게 보이는 단추보다 넓고 위의 이름까지 덮는다. 서로 겹치지 않는다. */
export function buttonAt(x, y) {
  return BUTTONS.find(([, , bx, by]) => Math.abs(x - bx) <= 20.5 && y >= by - 15.5 && y <= by + 21.5)?.[0] ?? null;
}

/** 부품을 모두 만든다. m은 재질 모음. */
export function makeParts(m) {
  const parts = [];
  const add = (kind, name, role, home, step, pull, object, more = {}) => {
    parts.push({ id: more.id ?? kind, kind, name, role, home, step, pull, object, press: null, ...more });
  };
  const group = (...meshes) => new THREE.Group().add(...meshes);

  // 0 바닥 ------------------------------------------------------------------
  const tray = roundRect(-344, -358, 688, 716, 14);
  const rim = roundRect(-344, -358, 688, 716, 14);
  rim.holes.push(new THREE.Path(roundRect(-340, -354, 680, 708, 11).getPoints()));
  const flat = (shape, depth, y) => place(slab(shape, depth), 0, y + depth, -9, 90);
  add("base", "바닥판", "모든 부품의 무게를 받치는 판", "body", 0, [0, -300, 0], group(
    solid(m.zinc, flat(tray, 4, 30), flat(rim, 26, 34), [-250, -20, 60].map((z) => place(box(640, 12, 24, 4), 0, 40, z)),
      FOUR.map(([, x, z]) => place(box(34, 36, 8), x * 252, 52, z * 110 - 20)), FOUR.map(([, x, z]) => place(box(34, 36, 8), x * 252, 52, z * 110 + 20))),
  ));
  for (const [where, x, z] of FOUR) {
    add("foot", `발 (${where})`, "높이를 맞춰 세탁기가 흔들리지 않게 한다", "body", 0, [x * 90, -480, z * 90], group(
      solid(m.rubber, place(rod(20, 11, 23), x * 290, 5.5, z * 300 - 9, 90)),
      solid(m.steel, place(rod(6, 18), x * 290, 20, z * 300 - 9, 90), place(rod(12, 6, 12, 6), x * 290, 26, z * 300 - 9, 90)),
    ), { id: `foot-${where}` });
  }

  // 1 몸체 ------------------------------------------------------------------
  for (const [where, x] of TWO) {
    add("side", `옆판 (${where})`, "몸체의 옆면. 눌러 만든 줄무늬가 떨림을 줄인다", "body", 1, [x * 760, 0, 0], solid(m.paint,
      place(box(3, 908, 718), x * 347.5, 517, -10),
      [-230, -80, 70, 220].map((z) => place(box(3, 640, 46, 1.4), x * 344.8, 520, z)),
      place(box(20, 780, 3), x * 337, 453, 347.4), place(box(20, 908, 3), x * 337, 517, -367.4)), { id: `side-${where}`, shell: true });
  }
  const back = roundRect(-326, 63, 652, 908, 4);
  back.holes.push(new THREE.Path(roundRect(-230, 262, 460, 506, 60).getPoints()));
  add("back", "뒤판", "몸체를 네모로 붙잡고, 모터를 고칠 큰 구멍이 있다", "body", 1, [0, 0, -900], solid(m.paint, place(slab(back, 3), 0, 0, -373)), { shell: true });
  for (const [where, z] of [["앞", 1], ["뒤", -1]]) {
    add("brace", `위쪽 가로대 (${where})`, "통을 매단 스프링이 걸리는 뼈대", "body", 1, [0, 430, z * 60], solid(m.zinc,
      place(box(690, 2.5, 30), 0, 969, z * 120), place(box(690, 13, 2.5), 0, 963, z * 120 - 14), place(box(690, 13, 2.5), 0, 963, z * 120 + 14)), { id: `brace-${where}` });
  }

  // 2 드럼 ------------------------------------------------------------------
  add("drum-body", "드럼 몸통", "빨래가 도는 스테인리스 통. 구멍으로 물이 드나든다", "drum", 2, [0, 0, 560], solid(m.stainless, perforated(268, -176, 228, 96, 23, 4.4)));
  add("drum-front", "드럼 앞테", "빨래가 걸리지 않게 둥글게 만 드럼 입구", "drum", 2, [0, 0, 640], solid(m.stainless,
    turn([[270, 224], [270, 238], [262, 246], [214, 250], [200, 246], [196, 238], [198, 237], [202, 243], [214, 247], [261, 243], [267, 237], [267, 224]], 96)));
  add("drum-back", "드럼 뒤판", "드럼의 바닥. 힘을 스파이더로 넘긴다", "drum", 2, [0, 0, 460], solid(m.stainless,
    turn([[270, -168], [270, -180], [240, -183], [200, -176], [90, -176], [60, -183], [0.1, -183], [0.1, -181], [60, -181], [90, -174], [200, -174], [240, -181], [267, -178], [267, -168]], 96)));
  for (let i = 0; i < 3; i++) {
    const fin = new THREE.Shape();
    fin.moveTo(-37, -264).lineTo(37, -264).quadraticCurveTo(26, -238, 13, -204).quadraticCurveTo(0, -192, -13, -204).quadraticCurveTo(-26, -238, -37, -264);
    const [px, py] = polar(420, 270 + i * 120);
    add("lifter", `리프터 ${i + 1}`, "빨래를 들어 올렸다가 떨어뜨리는 지느러미", "drum", 2, [px, py, 560],
      solid(m.plastic, place(slab(fin, 370, 5), 0, 0, -160, 0, 0, i * 120)), { id: `lifter-${i + 1}` });
  }
  add("spider", "스파이더", "드럼과 축을 잇는 세 발 주물. 도는 힘을 모두 받는다", "drum", 2, [0, 0, 380], solid(m.cast,
    place(rod(46, 20), 0, 0, -195),
    around(3, () => {
      const arm = new THREE.Shape();
      arm.moveTo(30, -27).lineTo(236, -15).quadraticCurveTo(252, 0, 236, 15).lineTo(30, 27).closePath();
      return place(slab(arm, 14, 3), 0, 0, -204);
    }, 30),
    around(3, () => place(rod(14, 6.5), 236, 0, -187), 30), around(3, () => place(box(150, 5, 8), 130, 0, -188.5), 30)));
  add("shaft", "드럼 축", "드럼의 무게를 받으며 모터의 힘을 그대로 전한다", "drum", 2, [0, 0, 300], solid(m.steel,
    place(rod(17, 62), 0, 0, -236), place(rod(14, 20), 0, 0, -277), around(16, () => place(box(3, 3, 18), 14.6, 0, -277))));

  // 3 통 뒤쪽 ---------------------------------------------------------------
  const lugs = (z) => TWO.map(([, x]) => [place(box(66, 12, 22, 3), x * 299, 140, z), place(box(34, 22, 26, 3), x * 178, -255, z > 0 ? 110 : -110)]);
  add("tub-back", "바깥 통 뒤쪽", "물을 담는 통의 뒤 절반. 가운데에 베어링 자리가 있다", "tub", 3, [0, 0, -200], solid(m.tub,
    turn([[300, 16], [300, -196], [288, -212], [56, -212], [56, -266], [36.5, -266], [36.5, -245.5], [24, -245.5], [24, -236.5], [40.5, -236.5], [40.5, -216.5], [44.5, -216.5], [44.5, -206], [286, -206], [294, -194], [294, 16]], 96),
    turn([[299, 6], [312, 6], [312, 16], [299, 16]], 96), turn([[146, -230], [150, -230], [150, -211], [146, -211]]),
    around(18, () => place(box(138, 4, 16), 219, 0, -219)), lugs(-120)));
  const bearing = (outer, middle, inner, ball, z, depth) => group(
    solid(m.steel, turn([[outer, z], [outer, z + depth], [middle + ball * 0.6, z + depth], [middle + ball * 0.6, z]]), turn([[middle - ball * 0.6, z], [middle - ball * 0.6, z + depth], [inner, z + depth], [inner, z]])),
    solid(m.stainless, around(11, () => place(new THREE.SphereGeometry(ball, 14, 10), middle, 0, z + depth / 2))));
  add("bearing-front", "앞 베어링", "드럼 축을 떠받치는 큰 구슬 베어링", "tub", 3, [0, 0, 190], bearing(40, 28.6, 17.4, 5, -236, 18));
  add("bearing-back", "뒤 베어링", "축의 뒤끝이 흔들리지 않게 잡는다", "tub", 3, [0, 0, -290], bearing(36, 26.6, 17.4, 4.2, -262, 16));
  add("seal", "축 고무", "통의 물이 베어링으로 새지 않게 막는다", "tub", 3, [0, 0, 230], solid(m.rubber,
    turn([[44, -216], [44, -207.5], [17.5, -207.5], [17.5, -210], [30, -211], [38, -216]])));

  // 4 통 앞쪽 ---------------------------------------------------------------
  add("tub-seam", "통 고무줄", "통의 앞뒤가 만나는 자리를 물 새지 않게 막는다", "tub", 4, [0, 0, 960], solid(m.rubber, turn([[296, 16.4], [306, 16.4], [306, 19.6], [296, 19.6]], 96)));
  const inlet = polar(306, 118);
  add("tub-front", "바깥 통 앞쪽", "물을 담는 통의 앞 절반. 아래에 배수 구멍이 있다", "tub", 4, [0, 0, 1060], solid(m.tub,
    turn([[300, 20], [300, 236], [290, 252], [228, 262], [214, 262], [214, 280], [207, 280], [207, 256], [226, 256], [287, 246], [294, 234], [294, 20]], 96),
    turn([[299, 20], [312, 20], [312, 30], [299, 30]], 96), lugs(120),
    place(turn([[20, 0], [24, 0], [24, 34], [20, 34]], 28), 0, -330, 100, -90),
    place(turn([[11, 0], [14, 0], [14, 26], [11, 26]], 24), inlet[0] - 5.6, inlet[1] + 10.6, 60, 90, 0, 28)));
  for (let i = 0; i < 12; i++) {
    const [x, y] = polar(306.5, i * 30 + 15);
    add("tub-bolt", `통 나사 ${i + 1}`, "통의 앞뒤를 조인다", "tub", 4, [0, 0, 1330], solid(m.steel, place(rod(2.6, 26), x, y, 18), place(rod(5.2, 5, 5.2, 6), x, y, 33)), { id: `tub-bolt-${i + 1}` });
  }
  for (const [where, x] of TWO) {
    const [from, to] = x > 0 ? [-78, 78] : [102, 258];
    add("weight-front", `앞 균형추 (${where})`, "무거운 덩어리. 빠르게 돌 때 통이 튀지 않게 누른다", "tub", 4, [x * 190, 0, 1370], solid(m.concrete,
      place(slab(sector(227, 290, from, to), 42, 4), 0, 0, 264.5)), { id: `weight-front-${where}` });
  }
  add("weight-top", "위 균형추", "통 위에 얹은 무거운 덩어리", "tub", 4, [60, 520, 0], solid(m.concrete, place(slab(sector(303, 350, 62, 102), 168, 5), 0, 0, -184)));
  const heat = 282;
  add("heater", "히터", "통 바닥에서 물을 데운다. 95도가 한계다", "tub", 4, [0, -170, 1420], group(
    solid(m.steel, [-7, 7].map((a) => { const [x, y] = polar(heat, 270 + a); return place(rod(4.4, 390), x, y, 65); }),
      hose([[polar(heat, 263)[0], polar(heat, 263)[1], -128], [polar(heat, 266)[0], polar(heat, 266)[1], -146], [polar(heat, 270)[0], polar(heat, 270)[1], -151], [polar(heat, 274)[0], polar(heat, 274)[1], -146], [polar(heat, 277)[0], polar(heat, 277)[1], -128]], 4.4)),
    solid(m.black, place(box(86, 18, 8, 3), 0, -280, 264)), solid(m.brass, [-26, 26].map((x) => place(box(6, 1.5, 14), x, -280, 274)))));
  add("thermistor", "온도 센서", "물 온도를 재어 기판에 알린다", "tub", 4, [0, -260, 1460], group(
    solid(m.stainless, place(rod(3.4, 60), 0, -280.5, 238)), solid(m.plastic, place(rod(7, 12), 0, -280.5, 275))));

  // 5 모터 ------------------------------------------------------------------
  add("stator", "스테이터", "구리선을 감은 고정 전자석 36개", "tub", 5, [0, 0, -420], group(
    solid(m.core, turn([[63, -252], [88, -252], [88, -222], [63, -222]]), around(36, () => place(box(28, 5.4, 28), 101, 0, -237)), around(36, () => place(box(3.4, 9.6, 28), 116, 0, -237))),
    solid(m.copper, around(36, () => place(box(20, 10.6, 34, 3), 101, 0, -237))),
    solid(m.plastic, turn([[57, -248], [63.5, -248], [63.5, -219], [57, -219]]), around(6, () => place(rod(5, 5), 73, 0, -254), 30))));
  const cup = new THREE.Shape().absarc(0, 0, 138, 0, Math.PI * 2, false);
  cup.holes.push(circle(0, 0, 18));
  for (let i = 0; i < 12; i++) {
    const slot = sector(58, 108, i * 30 + 6, i * 30 + 24);
    cup.holes.push(new THREE.Path(slot.getPoints(10).reverse()));
  }
  add("rotor", "로터", "자석이 박힌 컵. 드럼 축에 바로 물려 벨트 없이 돌린다", "drum", 5, [0, 0, -560], group(
    solid(m.zinc, place(slab(cup, 3), 0, 0, -281), turn([[135, -280], [138, -280], [138, -221], [135, -221]], 80), around(12, () => place(box(74, 3, 6), 84, 0, -284))),
    solid(m.plastic, turn([[17.8, -287], [40, -287], [40, -281], [30, -270], [17.8, -270]])),
    solid(m.magnet, around(48, () => place(box(8, 14.6, 32), 130, 0, -238)))));
  add("rotor-bolt", "로터 나사", "로터를 축 끝에 조인다", "drum", 5, [0, 0, -680], solid(m.steel, place(rod(7, 28), 0, 0, -277), place(rod(24, 3), 0, 0, -289.5), place(rod(13, 9, 13, 6), 0, 0, -295.5)));

  // 6 매달기 ----------------------------------------------------------------
  for (const [where, x, z] of FOUR) {
    add("spring", `스프링 (${where})`, "통을 위에서 매단다", "body", 6, [x * 260, 230, z * 60], solid(m.steel, coil(x * 325, z * 120, 955, 646.5, 9, 1.7, 24)), { id: `spring-${where}` });
    const low = [x * 252, 58, z * 110];
    const high = [x * 186, AXIS - 274, z * 110];
    const mid = low.map((v, i) => v + (high[i] - v) * 0.62);
    add("damper", `댐퍼 (${where})`, "흔들림을 마찰로 삼켜 빨리 멎게 한다", "body", 6, [x * 300, -210, z * 60], group(
      solid(m.plastic, bar([low[0] - x * 5, low[1] + 11, low[2]], mid, 13)), solid(m.steel, bar(mid, high, 5.5)),
      solid(m.black, place(rod(10, 26), ...low), place(rod(8, 22), ...high))), { id: `damper-${where}` });
  }

  // 7 물길 ------------------------------------------------------------------
  add("valve", "급수 밸브", "전기로 여닫는 수도꼭지. 찬물과 더운물이 따로다", "body", 7, [240, 380, -420], group(
    solid(m.plastic, place(box(96, 30, 22, 4), 180, 905, -354), [-26, 26].map((x) => place(rod(12, 20), 180 + x, 905, -375)), place(rod(9, 14), 150, 905, -337)),
    solid(m.blue, place(rod(13, 34), 154, 934, -350, 90)), solid(m.red, place(rod(13, 34), 206, 934, -350, 90))), { id: "valve" });
  add("hose-in", "급수 호스", "밸브에서 세제함으로 물을 보낸다", "body", 7, [-40, 460, -160], solid(m.rubber, hose([[150, 905, -331], [148, 910, -300], [60, 925, -230], [-120, 930, -140], [-196, 920, -80], [-205, 915, -44]], 8.5)));
  const tank = [[-205, 849.5, 148, 194, 3, 376], [-205, 944.5, 148, 194, 3, 376], [-300.5, 897, 148, 3, 92, 376], [-109.5, 897, 148, 3, 92, 376], [-205, 897, -38.5, 194, 92, 3]];
  add("dispenser", "세제함", "물이 지나가며 세제를 통으로 씻어 내린다", "body", 7, [-560, 300, 200], solid(m.tub, tank.map(([x, y, z, w, h, d]) => place(box(w, h, d), x, y, z)), place(rod(14, 14), -205, 841.5, 60, 90)));
  add("drawer", "세제 서랍", "세제와 섬유유연제를 나눠 담는다. 앞을 누르면 열린다", "body", 7, [-560, 300, 760], group(
    solid(m.plastic, place(box(184, 3, 356), -205, 858, 160), [-296, -236, -176, -114].map((x) => place(box(2.5, 56, 356), x, 887, 160)), [-17, 338].map((z) => place(box(184, 56, 2.5), -205, 887, z))),
    solid(m.dark, place(slab(roundRect(-300, 863, 190, 104, 6), 26, 2), 0, 0, 340)), solid(m.stainless, place(box(120, 4, 5, 1.5), -205, 876, 367))), { press: "drawer" });
  add("hose-tub", "세제함 호스", "세제 섞인 물을 통으로 흘려보낸다", "body", 7, [-420, 160, 120], solid(m.rubber, bellows([[-205, 836, 60], [-204, 822, 60], [-172, 806, 60], [-156, 797, 60]], 17, 2, 7)));
  add("hose-sump", "배수 주름 호스", "통 바닥의 물을 펌프로 모은다. 통이 흔들려도 늘어난다", "body", 7, [120, -170, 200], solid(m.rubber, bellows([[0, 172, 100], [2, 150, 104], [50, 116, 170], [104, 112, 232], [148, 112, 246]], 26, 3, 12)));
  add("pump", "배수 펌프", "물을 세탁기 밖으로 밀어낸다", "body", 7, [560, -60, 200], group(
    solid(m.tub, place(rod(38, 48), 190, 112, 249), place(turn([[27.5, 273], [32, 273], [32, 336], [27.5, 336]], 40), 190, 112, 0), place(rod(13, 24), 196, 156, 249, 90)),
    solid(m.core, place(rod(29, 40), 190, 112, 204)), solid(m.copper, place(rod(24, 14), 190, 112, 177))));
  add("filter", "배수 필터", "단추나 동전을 걸러 펌프를 지킨다. 손으로 돌려 뺀다", "body", 7, [560, -60, 480], group(
    solid(m.plastic, place(rod(26, 9), 190, 112, 341), place(box(9, 40, 8, 2), 190, 112, 345), around(7, () => place(box(3, 6, 52), 21, 0, 0)).map((g) => place(g, 190, 112, 310)), place(turn([[18, 284], [23.5, 284], [23.5, 288], [18, 288]], 32), 190, 112, 0))));
  add("hose-out", "배수 호스", "펌프에서 뒤쪽 위로 올라가 하수구로 나간다", "body", 7, [520, 0, -120], solid(m.rubber, hose([[196, 168, 249], [205, 184, 246], [270, 196, 214], [320, 216, 140], [327, 280, -20], [327, 460, -200], [312, 700, -300], [292, 800, -340], [290, 806, -377]], 11)));
  add("pressure", "수위 센서", "공기 눌림으로 물 높이를 안다", "body", 7, [420, 340, -80], group(
    solid(m.plastic, place(rod(21, 20), 290, 905, -40, 90)), solid(m.zinc, place(box(38, 2.5, 30), 325, 917, -40)), solid(m.rubber, hose([[290, 895, -40], [292, 876, -40], [322, 850, -40], [331, 700, -36], [331, 480, -30], [312, 340, -20], [250, 282, -20], [195, 268, -20]], 3.6))));

  // 8 전기 ------------------------------------------------------------------
  add("mainboard", "제어 기판", "세탁기의 머리. 새 기능의 코드가 여기에 들어간다", "body", 8, [420, 420, 260], group(
    solid(m.zinc, [100, 280].map((x) => [place(box(20, 70, 2.5), x, 921, 136.8), place(box(20, 2.5, 16), x, 887, 143)])),
    solid(m.black, place(box(262, 3, 156), 168, 887, 226), [98, 354].map((z) => place(box(262, 14, 2.5), 168, 894, z - 50 * Math.sign(z - 200) + (z > 200 ? 0 : 1)))),
    solid(m.board, place(box(250, 2, 146), 168, 891, 226)),
    solid(m.dark, place(box(34, 5, 34), 120, 894.5, 250), place(box(22, 4, 14), 170, 894, 262), place(box(20, 4, 12), 84, 894, 190), [230, 252, 274].map((x) => place(box(12, 20, 5), x, 902, 200))),
    solid(m.zinc, place(box(84, 26, 12), 252, 905, 180), [218, 230, 242, 254, 266, 278].map((x) => place(box(2, 26, 22), x, 905, 180))),
    solid(m.blue, [70, 92].map((x) => place(rod(9, 34), x, 909, 280, 90)), place(rod(7, 26), 116, 905, 284, 90)),
    solid(m.plastic, [150, 184, 218, 252].map((x) => place(box(26, 12, 10), x, 898, 290)))));
  add("noise-filter", "노이즈 필터", "집 전기의 잡음을 걸러 낸다", "body", 8, [300, 480, -240], group(solid(m.zinc, place(box(62, 38, 46, 3), 256, 925, -300)), solid(m.plastic, place(box(20, 8, 20), 256, 948, -300))));
  const strand = (points, colors) => group(...colors.map((color, i) => {
    const spin = rad((360 / colors.length) * i);
    return solid(m[color], hose(points.map(([x, y, z]) => [x + Math.cos(spin) * 3, y + Math.sin(spin) * 3, z + Math.sin(spin) * 1.5]), 2.3, 8));
  }));
  add("wire-motor", "모터 전선", "기판에서 스테이터로 가는 세 가닥", "body", 8, [0, 520, -200], strand([[150, 904, 296], [120, 922, 250], [30, 912, 60], [24, 896, -180], [44, 870, -290], [60, 760, -300], [66, 690, -262], [56, 658, -236], [54, 650, -219]], ["red", "blue", "yellow"]));
  add("wire-pump", "펌프 전선", "배수 펌프로 가는 전선", "body", 8, [620, 60, 60], strand([[254, 904, 296], [300, 900, 300], [328, 850, 300], [328, 500, 300], [322, 260, 262], [286, 170, 200], [217, 122, 186]], ["blue", "yellow"]));
  add("wire-lock", "문 잠금 전선", "문이 잠겼는지 기판에 알린다", "body", 8, [480, 120, 420], strand([[220, 904, 297], [250, 890, 316], [306, 850, 326], [306, 620, 334], [276, 550, 337], [262, 533, 337]], ["red", "yellow"]));
  add("cord", "전원 코드", "벽의 콘센트에 꽂는다", "body", 8, [260, 120, -560], group(solid(m.black, hose([[270, 925, -324], [276, 925, -350], [278, 915, -376], [286, 700, -381], [306, 200, -381], [308, 60, -390]], 4)), solid(m.plastic, place(box(26, 34, 22, 5), 308, 36, -392)), solid(m.brass, [-7, 7].map((x) => place(rod(2.2, 16), 308 + x, 12, -392, 90)))));

  // 9 앞판 ------------------------------------------------------------------
  const front = roundRect(-349, 153, 698, 701, 5);
  front.holes.push(circle(0, AXIS, 206), new THREE.Path(roundRect(225, AXIS - 13, 15, 26, 3).getPoints()));
  add("front", "앞판", "문이 달리는 앞면. 둥근 구멍 가장자리에 문 고무가 물린다", "body", 9, [0, 0, 1660], solid(m.face, place(slab(front, 14, 2, 64), 0, 0, 350)), { shell: true });
  const kick = roundRect(-349, 63, 698, 88, 6);
  kick.holes.push(new THREE.Path(roundRect(141, 81, 98, 62, 6).getPoints()));
  add("kick", "아래 덮개", "배수 필터를 청소할 때 여는 쪽", "body", 9, [0, -110, 1660], solid(m.face, place(slab(kick, 14, 2), 0, 0, 350)), { shell: true });
  add("flap", "필터 뚜껑", "이 안에 배수 필터가 있다", "body", 9, [0, -110, 1840], solid(m.plastic, place(slab(roundRect(142.5, 82.5, 95, 59, 5), 11, 1.5), 0, 0, 352)), { shell: true });
  const fold = [[217, 268], [217, 284], [212, 291], [219.5, 299], [212, 307], [219.5, 315], [212, 324], [203.5, 334], [203, 350], [203, 363], [207, 367.4]];
  add("gasket", "문 고무", "주름진 고무. 흔들리는 통과 멈춘 앞판 사이를 물 새지 않게 잇는다", "body", 9, [0, 0, 1400], solid(m.rubber,
    place(turn([...fold.map(([r, z]) => [r + 1.4, z]), ...fold.map(([r, z]) => [r - 1.4, z]).reverse()], 96), 0, AXIS, 0)));
  for (const [where, r, z, pull] of [["안쪽", 220.8, 274, 1230], ["바깥쪽", 210.4, 367.4, 1560]]) {
    add("clamp", `고무 조임 링 (${where})`, "문 고무가 빠지지 않게 조이는 철사", "body", 9, [0, 0, pull], solid(m.stainless, place(new THREE.TorusGeometry(r, 1.7, 10, 96), 0, AXIS, z)), { id: `clamp-${where}` });
  }
  add("lock", "문 잠금장치", "도는 동안 문고리를 붙잡아 열리지 않게 한다", "body", 9, [260, 0, 1180], group(solid(m.black, place(box(46, 70, 6, 2), 246, AXIS, 318.5), [-31, 31].map((y) => place(box(46, 8, 27), 246, AXIS + y, 335))), solid(m.brass, place(box(5, 30, 10), 262, AXIS, 330))));

  // 10 문 -------------------------------------------------------------------
  const onDoor = (object) => { object.position.set(-HINGE[0], 0, -HINGE[2]); return new THREE.Group().add(object); };
  add("door-inner", "문 안쪽 틀", "유리를 문에 물린다", "door", 10, [0, 0, 1960], onDoor(solid(m.plastic, turn([[166, 374], [237, 374], [237, 385], [166, 385]], 96))), { press: "door" });
  add("door-glass", "문 유리", "안쪽으로 볼록한 유리 그릇. 빨래를 드럼 쪽으로 민다", "door", 10, [0, 0, 2130], onDoor(solid(m.glass,
    turn([[187, 385.4], [187, 391], [166, 391], [160, 382], [157, 342], [135, 303], [98, 288], [0.1, 283], [0.1, 287], [97, 292], [131, 306], [152, 344], [155, 385.4]], 96))), { press: "door" });
  add("door-outer", "문 바깥 틀", "손으로 잡는 둥근 테", "door", 10, [0, 0, 2330], onDoor(solid(m.plastic,
    turn([[242, 374], [246, 381], [246, 400], [236, 422], [206, 434], [178, 431], [172.5, 420], [172.5, 392.4], [188.5, 392.4], [188.5, 386.4], [238.5, 386.4], [238.5, 374]], 128))), { press: "door" });
  add("door-cover", "문 덮개 유리", "겉에서 보이는 어두운 유리", "door", 10, [0, 0, 2520], onDoor(solid(m.smoke, turn([[171.5, 420], [171.5, 425], [120, 432], [0.1, 436], [0.1, 433], [119, 429], [166, 420]], 96))), { press: "door" });
  add("door-handle", "문손잡이", "당기면 문고리가 풀린다", "door", 10, [120, 0, 2430], onDoor(solid(m.stainless, place(slab(sector(214, 243, -24, 24), 28, 4), 0, 0, 417))), { press: "door" });
  add("door-latch", "문고리", "문이 닫히면 잠금장치에 걸린다", "door", 10, [120, 0, 1860], onDoor(solid(m.steel, place(box(7, 18, 45), 232.5, 0, 352), place(box(12, 18, 6), 229, 0, 330))));
  add("hinge", "경첩", "문의 무게를 받으며 돌게 한다", "body", 10, [-260, 0, 1760], group(solid(m.steel, place(box(34, 96, 3), -285, AXIS, 366), [-42, 0, 42].map((y) => place(rod(6.5, 16), HINGE[0], AXIS + y, HINGE[2], 90)), [-42, 0, 42].map((y) => place(box(16, 14, 3), -271, AXIS + y, 367)))));
  add("hinge-arm", "문 경첩 팔", "문을 경첩에 잇는다", "door", 10, [-200, 0, 1900], solid(m.steel, [-21, 21].map((y) => [place(rod(6, 18), 0, y, 0, 90), place(box(26, 14, 5), 13, y, 5.5)])));

  // 11 조작판과 덮개 ----------------------------------------------------------
  const face = roundRect(-349, 855, 698, 116.8, 5);
  face.holes.push(new THREE.Path(roundRect(-302, 861, 194, 108, 7).getPoints()), circle(DIAL[0], DIAL[1], DIAL[2] + 2));
  face.holes.push(new THREE.Path(roundRect(DISPLAY[0], DISPLAY[1], DISPLAY[2], DISPLAY[3], 5).getPoints()));
  for (const [, , x, y] of BUTTONS) face.holes.push(new THREE.Path(roundRect(x - 18, y - 11, 36, 22, 6).getPoints()));
  for (const dx of [-6, 0, 6]) face.holes.push(circle(MIC[0] + dx, MIC[1], 1.3));
  add("panel", "조작판", "버튼과 표시창이 박히는 판", "body", 11, [0, 240, 1660], solid(m.dark, place(slab(face, 14, 1.5, 32), 0, 0, FACE - 14)), { shell: true });
  add("display-board", "표시 기판", "버튼이 눌린 것을 읽고 글자를 띄운다", "body", 11, [0, 240, 1460], group(solid(m.board, place(box(346, 72, 2), 160, 914, 327)), solid(m.brass, [12, 201.5].map((x) => place(rod(3, 22), x, 914, 339))), solid(m.plastic, BUTTONS.map(([, , x, y]) => place(box(10, 10, 6), x, y, 331))), solid(m.black, place(box(60, 12, 5), 110, 890, 330.5))));
  add("display", "표시창", "코스와 남은 시간을 보여 준다", "body", 11, [0, 240, 1830], solid(m.screen, place(slab(roundRect(DISPLAY[0] + 1, DISPLAY[1] + 1, DISPLAY[2] - 2, DISPLAY[3] - 2, 4), 18, 1), 0, 0, 342)));
  add("mic", "마이크", "말소리를 듣는다. 조작판의 작은 구멍 세 개 바로 뒤에 있다", "body", 11, [0, 240, 1560], group(
    solid(m.stainless, place(box(14, 5, 2.6), MIC[0], MIC[1], 329.7)), solid(m.rubber, place(box(22, 9, 18.4), MIC[0], MIC[1], 340.4))));
  add("dial", "코스 다이얼", "돌려서 코스를 고른다", "body", 11, [0, 240, 1960], group(
    solid(m.stainless, place(rod(DIAL[2], 26, DIAL[2] - 2, 64), DIAL[0], DIAL[1], 366), around(48, () => place(box(1.6, 1.6, 20), DIAL[2] - 0.4, 0, 0)).map((g) => place(g, DIAL[0], DIAL[1], 365))),
    solid(m.steel, place(rod(5, 24), DIAL[0], DIAL[1], 341))), { press: "dial" });
  for (const [press, name, x, y] of BUTTONS) {
    add("button", `${name} 버튼`, press === "mic" ? "누르고 말하면 세탁기가 듣는다" : `누르면: ${name}`, "body", 11, [0, 240, 1960], solid(press === "start" ? m.start : m.plastic, place(slab(roundRect(x - 16.5, y - 9.5, 33, 19, 5), 24, 1.5), 0, 0, 344)), { id: `button-${press}`, press });
  }
  const lid = roundRect(-350, -371, 700, 737, 12);
  add("top", "위판", "몸체를 덮는 뚜껑", "body", 11, [0, 640, 0], solid(m.paint, place(slab(lid, 17.5, 4), 0, 990, 0, 90)), { shell: true });
  const cover = roundRect(-246, 246, 492, 538, 66);
  for (let i = 0; i < 7; i++) cover.holes.push(new THREE.Path(roundRect(-90, 330 + i * 18, 180, 7, 3).getPoints()));
  add("back-cover", "뒷덮개", "모터를 덮는 판. 틈으로 열이 빠진다", "body", 11, [0, 0, -1080], solid(m.zinc, place(slab(cover, 6, 1.5), 0, 0, -380), place(new THREE.TorusGeometry(150, 3, 8, 64), 0, 590, -379)), { shell: true });
  [[-238, 300], [-238, 515], [-238, 730], [238, 300], [238, 515], [238, 730]].forEach(([x, y], i) => {
    add("screw", `뒷덮개 나사 ${i + 1}`, "뒷덮개를 뒤판에 조인다", "body", 11, [0, 0, -1200], solid(m.steel, place(rod(5, 3), x, y, -382), place(rod(2, 14), x, y, -374)), { id: `screw-${i + 1}`, shell: true });
  });
  return parts;
}
