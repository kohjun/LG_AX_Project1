import assert from "node:assert/strict";
import { test } from "node:test";
import * as THREE from "three";
import { MeshBVH } from "three-mesh-bvh";
import { SIZE, STEPS } from "../src/parts.js";
import { buildWasher } from "../src/washer.js";

const washer = buildWasher();
const { parts, root, homes } = washer;

/** 부품 하나를 지금 놓인 자리의 덩어리들로 */
function solids(part) {
  const found = [];
  part.object.traverse((mesh) => {
    if (!mesh.isMesh) return;
    mesh.geometry.boundsTree ??= new MeshBVH(mesh.geometry);
    found.push(mesh);
  });
  return found;
}

function touching(a, b) {
  for (const part of [a, b]) part.object.updateWorldMatrix(true, true); // 문이나 드럼을 돌렸으면 그 자리부터 다시 잡는다. 빼먹으면 돌리기 전의 자리로 판정한다
  if (!new THREE.Box3().setFromObject(a.object).intersectsBox(new THREE.Box3().setFromObject(b.object))) return false;
  return solids(a).some((one) => solids(b).some((two) => one.geometry.boundsTree.intersectsGeometry(two.geometry, one.matrixWorld.clone().invert().multiply(two.matrixWorld))));
}

// 나사, 관, 전선처럼 실제로도 끼우거나 뚫고 지나가는 짝
const JOINED = new Set(`
back cord|back hose-out|back screw|back valve|back-cover screw|damper tub-back
damper tub-front|display-board panel|door-handle door-outer|door-inner door-latch|door-inner hinge-arm|door-outer hinge-arm
drum-back drum-body|drum-body drum-front|heater thermistor|heater tub-front|hose-in valve|hose-out pump
lock wire-lock|mainboard wire-lock|mainboard wire-motor|mainboard wire-pump|pressure tub-back|pump wire-pump
rotor-bolt shaft|shaft spider|spring tub-back|spring tub-front|thermistor tub-front|tub-back tub-bolt
tub-bolt tub-front|tub-bolt tub-seam
`.trim().split(/[|\n]/).map((pair) => pair.trim().split(" ").sort().join(" ")));

test("부품이 모두 있고 이름이 겹치지 않는다", () => {
  assert.equal(new Set(parts.map((part) => part.id)).size, parts.length);
  assert.ok(new Set(parts.map((part) => part.kind)).size >= 55, "종류");
  assert.ok(parts.length >= 95, "개수");
  for (const part of parts) assert.ok(part.name && part.role && part.object, part.id);
  assert.deepEqual([...new Set(parts.map((part) => part.step))].sort((a, b) => a - b), STEPS.map((_, i) => i));
});

test("완성한 크기가 실제 제품 크기와 같다", () => {
  washer.assemble(1);
  root.updateMatrixWorld(true);
  const size = new THREE.Box3();
  for (const part of parts) if (part.id !== "cord") size.expandByObject(part.object);
  const got = size.getSize(new THREE.Vector3());
  assert.deepEqual([got.x, got.y, got.z].map(Math.round), [SIZE.width, SIZE.height, SIZE.depth], JSON.stringify(size));
});

test("완성했을 때 부품이 서로 파고들지 않는다", () => {
  washer.assemble(1);
  const wrong = [];
  for (let i = 0; i < parts.length; i++) {
    for (let j = i + 1; j < parts.length; j++) {
      const [a, b] = [parts[i], parts[j]];
      if (JOINED.has([a.kind, b.kind].sort().join(" ")) || !touching(a, b)) continue;
      wrong.push(`${a.id} / ${b.id}`);
    }
  }
  assert.deepEqual(wrong, []);
});

test("맞닿아도 된다고 적은 짝은 정말로 맞닿아 있다", () => {
  washer.assemble(1);
  const met = new Set();
  for (const a of parts) for (const b of parts) if (a !== b && JOINED.has([a.kind, b.kind].sort().join(" ")) && touching(a, b)) met.add([a.kind, b.kind].sort().join(" "));
  assert.deepEqual([...JOINED].filter((pair) => !met.has(pair)), []);
});

test("일부러 어긋나게 끼우면 겹침을 잡아낸다", () => {
  washer.assemble(1);
  const part = (id) => parts.find((one) => one.id === id);
  for (const [id, other, move] of [["drum-body", "tub-front", [30, 0, 0]], ["door-glass", "gasket", [0, 60, 0]], ["rotor", "stator", [16, 0, 0]], ["weight-top", "tub-back", [0, -8, 0]]]) {
    assert.equal(touching(part(id), part(other)), false, id);
    part(id).object.position.set(...move);
    assert.equal(touching(part(id), part(other)), true, id);
    part(id).object.position.set(0, 0, 0);
  }
});

const NUDGES = [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]];

/** 어느 쪽으로든 3mm 안에 붙어 있는가. 조립할 때 두는 틈은 이보다 작다. */
function close(a, b) {
  if (!new THREE.Box3().setFromObject(a.object).expandByScalar(3).intersectsBox(new THREE.Box3().setFromObject(b.object))) return false;
  return [[0, 0, 0], ...NUDGES, ...NUDGES.map((way) => way.map((v) => v * 3))].some((way) => {
    a.object.position.set(...way);
    const met = touching(a, b);
    a.object.position.set(0, 0, 0);
    return met;
  });
}

test("허공에 떠 있는 부품 없이 모두 이어져 있다", () => {
  washer.assemble(1);
  const joined = new Set([parts[0]]);
  for (const one of joined) for (const other of parts) if (!joined.has(other) && close(one, other)) joined.add(other);
  assert.deepEqual(parts.filter((part) => !joined.has(part)).map((part) => part.id), []);
});

test("드럼이 한 바퀴 도는 동안 통이나 히터에 닿지 않는다", () => {
  washer.assemble(1);
  const turning = parts.filter((part) => part.home === "drum");
  const still = parts.filter((part) => part.home === "tub" || part.kind === "gasket" || part.kind === "wire-motor");
  const wrong = new Set();
  for (let angle = 0; angle < 120; angle += 7.5) {
    homes.drum.rotation.z = THREE.MathUtils.degToRad(angle);
    for (const a of turning) for (const b of still) if (touching(a, b)) wrong.add(`${a.id} / ${b.id}`);
  }
  homes.drum.rotation.z = 0;
  assert.deepEqual([...wrong], []);
});

/** 문을 닫힌 데서 110도까지 열어 가며 닿는 것을 모은다. 화면은 108도까지 연다. */
function doorHits() {
  const swing = parts.filter((part) => part.home === "door" && !["door-latch", "hinge-arm"].includes(part.kind));
  const still = parts.filter((part) => ["front", "kick", "panel", "gasket", "clamp", "dial", "button", "drawer", "drum-front"].includes(part.kind));
  const hits = [];
  for (let angle = 0; angle <= 110; angle += 5) {
    homes.door.rotation.y = -THREE.MathUtils.degToRad(angle);
    for (const a of swing) for (const b of still) if (touching(a, b)) hits.push({ door: a.id, other: b.id, angle });
  }
  homes.door.rotation.y = 0;
  return hits;
}

test("문이 열리는 동안 앞판과 조작판에 닿지 않는다", () => {
  washer.assemble(1);
  assert.deepEqual(doorHits(), []);
});

test("문이 반 넘게 열린 뒤에야 닿는 것도 잡아낸다", () => {
  washer.assemble(1);
  const dial = parts.find((part) => part.id === "dial");
  dial.object.position.set(-298, -413, 253); // 다이얼을 활짝 열린 문만 지나는 자리(경첩의 왼쪽 앞)에 둔다
  const hits = doorHits();
  dial.object.position.set(0, 0, 0);
  assert.ok(hits.length > 0, "닿는 것을 하나도 잡지 못했다");
  for (const hit of hits) {
    assert.equal(hit.other, "dial", JSON.stringify(hit));
    assert.ok(hit.angle > 50, JSON.stringify(hit));
  }
});

test("분해하면 모두 떨어지고, 조립하면 모두 제자리로 온다", () => {
  washer.assemble(0);
  for (const part of parts) assert.ok(part.object.position.length() > 100, part.id);
  washer.assemble(1);
  for (const part of parts) assert.ok(part.object.position.length() < 1e-6, part.id);
});
