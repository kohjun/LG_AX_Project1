// 부품을 깎고, 접고, 굽는 기본 도구. 길이는 모두 mm다.
// 좌표: x는 오른쪽, y는 위, z는 앞. 바닥 가운데가 (0, 0, 0)이다.
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { mergeGeometries, toCreasedNormals } from "three/addons/utils/BufferGeometryUtils.js";

export const rad = THREE.MathUtils.degToRad;

/** 돌려 깎기. 단면 [[반지름, z], ...]을 z축 둘레로 돌린다. 단면은 스스로 닫힌다. */
export function turn(profile, segments = 72, from = 0, sweep = 360) {
  const points = [...profile, profile[0]].map(([r, z]) => new THREE.Vector2(r, z));
  const lathe = new THREE.LatheGeometry(points, segments, rad(from), rad(sweep));
  lathe.rotateX(Math.PI / 2);
  return toCreasedNormals(lathe, rad(32));
}

/** 판이나 덩어리. 앞에서 본 모양을 z 방향으로 두껍게 한다. */
export function slab(shape, depth, bevel = 0, curve = 24) {
  return new THREE.ExtrudeGeometry(shape, {
    depth: depth - bevel * 2,
    bevelEnabled: bevel > 0,
    bevelThickness: bevel,
    bevelSize: bevel,
    bevelOffset: -bevel,
    bevelSegments: 2,
    curveSegments: curve,
  }).translate(0, 0, bevel);
}

export function box(w, h, d, round = 0) {
  return round ? new RoundedBoxGeometry(w, h, d, 2, round) : new THREE.BoxGeometry(w, h, d);
}

/** z축을 따라 놓인 원기둥 */
export function rod(radius, length, radius2 = radius, sides = 28) {
  return new THREE.CylinderGeometry(radius2, radius, length, sides).rotateX(Math.PI / 2);
}

/** 두 점을 잇는 막대 */
export function bar(a, b, radius, radius2 = radius, sides = 20) {
  const from = new THREE.Vector3(...a);
  const to = new THREE.Vector3(...b);
  const way = to.clone().sub(from);
  const geometry = new THREE.CylinderGeometry(radius2, radius, way.length(), sides);
  geometry.applyQuaternion(new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), way.clone().normalize()));
  return geometry.translate(...from.add(to).multiplyScalar(0.5).toArray());
}

/** 점들을 부드럽게 지나는 호스나 전선 */
export function hose(points, radius, sides = 12, steps = points.length * 14) {
  const curve = new THREE.CatmullRomCurve3(points.map((p) => new THREE.Vector3(...p)), false, "centripetal");
  return new THREE.TubeGeometry(curve, steps, radius, sides);
}

/** 주름 호스. 길을 따라가며 굵기가 오르내린다. */
export function bellows(points, radius, wave, folds, sides = 24) {
  const curve = new THREE.CatmullRomCurve3(points.map((p) => new THREE.Vector3(...p)), false, "centripetal");
  const steps = folds * 8;
  const tube = new THREE.TubeGeometry(curve, steps, radius, sides);
  const position = tube.attributes.position;
  const normal = tube.attributes.normal;
  for (let i = 0; i <= steps; i++) {
    const out = wave * Math.sin((i / steps) * folds * Math.PI * 2);
    for (let j = 0; j <= sides; j++) {
      const at = i * (sides + 1) + j;
      position.setXYZ(at, position.getX(at) + normal.getX(at) * out, position.getY(at) + normal.getY(at) * out, position.getZ(at) + normal.getZ(at) * out);
    }
  }
  tube.computeVertexNormals();
  return tube;
}

/** 위아래로 매달린 코일 스프링 */
export function coil(x, z, top, bottom, radius, wire, turns) {
  class Helix extends THREE.Curve {
    getPoint(t, target = new THREE.Vector3()) {
      const hook = Math.min(1, t * 12, (1 - t) * 12); // 양 끝은 가운데로 모여 고리가 된다
      const angle = t * turns * Math.PI * 2;
      return target.set(x + Math.cos(angle) * radius * hook, top + (bottom - top) * t, z + Math.sin(angle) * radius * hook);
    }
  }
  return new THREE.TubeGeometry(new Helix(), turns * 16, wire, 7);
}

export function place(geometry, x = 0, y = 0, z = 0, turnX = 0, turnY = 0, turnZ = 0) {
  if (turnX) geometry.rotateX(rad(turnX));
  if (turnY) geometry.rotateY(rad(turnY));
  if (turnZ) geometry.rotateZ(rad(turnZ));
  return geometry.translate(x, y, z);
}

/** 같은 것을 축 둘레에 고르게 놓는다. make(번호)는 각도 0(오른쪽)에 놓인 모양을 낸다. */
export function around(count, make, start = 0) {
  return Array.from({ length: count }, (_, i) => make(i).rotateZ(rad(start + (360 / count) * i)));
}

/** 여러 덩어리를 한 재질의 부품 하나로 붙인다. */
export function solid(material, ...pieces) {
  const plain = pieces.flat(3).map((piece) => {
    const geometry = piece.index ? piece.toNonIndexed() : piece;
    for (const name of Object.keys(geometry.attributes)) if (name !== "position" && name !== "normal") geometry.deleteAttribute(name);
    geometry.clearGroups();
    return geometry;
  });
  return new THREE.Mesh(plain.length === 1 ? plain[0] : mergeGeometries(plain), material);
}

export function roundRect(x, y, w, h, r) {
  const shape = new THREE.Shape();
  shape.moveTo(x + r, y).lineTo(x + w - r, y).absarc(x + w - r, y + r, r, -Math.PI / 2, 0, false);
  shape.lineTo(x + w, y + h - r).absarc(x + w - r, y + h - r, r, 0, Math.PI / 2, false);
  shape.lineTo(x + r, y + h).absarc(x + r, y + h - r, r, Math.PI / 2, Math.PI, false);
  shape.lineTo(x, y + r).absarc(x + r, y + r, r, Math.PI, Math.PI * 1.5, false);
  return shape;
}

export function circle(x, y, r) {
  return new THREE.Path().absarc(x, y, r, 0, Math.PI * 2, true);
}

/** 부채꼴 띠. 각도는 오른쪽이 0, 위가 90. */
export function sector(inner, outer, from, to) {
  const shape = new THREE.Shape();
  shape.absarc(0, 0, outer, rad(from), rad(to), false);
  shape.absarc(0, 0, inner, rad(to), rad(from), true);
  return shape;
}

/** 구멍이 실제로 뚫린 원통 판. 칸마다 네모 안에 여덟모 구멍을 낸다. */
export function perforated(radius, z0, z1, cols, rows, hole) {
  const position = [];
  const normal = [];
  const wide = (Math.PI * 2 * radius) / cols;
  const deep = (z1 - z0) / rows;
  const edge = [[1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0], [-1, -1], [0, -1], [1, -1]];
  const put = (u, z) => {
    const angle = u / radius;
    position.push(Math.cos(angle) * radius, Math.sin(angle) * radius, z);
    normal.push(-Math.cos(angle), -Math.sin(angle), 0);
  };
  for (let row = 0; row < rows; row++) {
    for (let col = 0; col < cols; col++) {
      const u = (col + 0.5) * wide;
      const z = z0 + (row + 0.5) * deep;
      const shift = (row % 2 ? 1 : -1) * wide * 0.2;
      const outer = edge.map(([a, b]) => [u + (a * wide) / 2, z + (b * deep) / 2]);
      const inner = edge.map(([a, b]) => {
        const long = Math.hypot(a, b);
        return [u + shift + (a / long) * hole, z + (b / long) * hole];
      });
      for (let i = 0; i < 8; i++) {
        const j = (i + 1) % 8;
        for (const point of [outer[i], inner[j], inner[i], outer[i], outer[j], inner[j]]) put(...point);
      }
    }
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(position, 3));
  geometry.setAttribute("normal", new THREE.Float32BufferAttribute(normal, 3));
  return geometry;
}
