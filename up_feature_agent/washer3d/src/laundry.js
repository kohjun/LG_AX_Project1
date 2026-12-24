// 드럼 안의 빨래와 물. 부품이 아니라 돌아가는 모습을 보여 주는 것이다.
import * as THREE from "three";
import { place, slab } from "./shapes.js";

const COLORS = ["#e9e3d8", "#6f93b3", "#c58a6a", "#46675f", "#d8bf62", "#a2667a", "#8d97a8", "#f1efe9", "#3f5573"];
const TURN = Math.PI * 2;

/** 멈춰 있을 때 i번째 빨래가 바닥에 쌓이는 자리 [x, y] */
function heap(i) {
  const x = ((i * 71) % 230) - 115;
  return [x, -205 + (i % 3) * 38 + Math.abs(x) * 0.32];
}

export function makeLaundry() {
  const group = new THREE.Group();
  const items = COLORS.map((color, i) => {
    const geometry = new THREE.IcosahedronGeometry(1, 5);
    const at = geometry.attributes.position;
    for (let v = 0; v < at.count; v++) {
      const [x, y, z] = [at.getX(v), at.getY(v), at.getZ(v)];
      const fold = 1 + 0.16 * Math.sin(x * 5 + i * 2) * Math.cos(z * 4 - i) + 0.09 * Math.sin(y * 9 + x * 7 + i);
      at.setXYZ(v, x * 78 * fold, y * 40 * fold, z * 84 * fold);
    }
    geometry.computeVertexNormals();
    const mesh = new THREE.Mesh(geometry, new THREE.MeshStandardMaterial({ color, roughness: 0.95 }));
    mesh.userData = { offset: (i * 0.381966) % 1, deep: -100 + ((i * 97) % 230), wall: (i / COLORS.length) * TURN };
    mesh.castShadow = true;
    group.add(mesh);
    return mesh;
  });
  return {
    group,
    count(kg) { items.forEach((item, i) => { item.visible = i < Math.max(2, Math.min(COLORS.length, Math.round(kg * 1.3))); }); },
    /** phase: 뒤집힌 횟수, drum: 드럼 각도, press: 벽에 붙은 정도(0 바닥, 1 벽), lift: 드럼이 들어 올리는 정도(0이면 바닥에 쌓인 그대로, 1이면 다 들려 돈다) */
    move(phase, drum, press, way, lift = 1) {
      items.forEach((item, i) => {
        const { offset, deep, wall } = item.userData;
        const p = (((phase + offset) % 1) + 1) % 1;
        const low = -Math.PI / 2 - way * 0.35;
        const high = -Math.PI / 2 + way * 2.15;
        let x, y;
        if (p < 0.55) {
          const angle = low + (high - low) * (p / 0.55);
          [x, y] = [Math.cos(angle) * 192, Math.sin(angle) * 192];
        } else {
          const fall = (p - 0.55) / 0.45;
          x = Math.cos(high) * 192 + (Math.cos(low) - Math.cos(high)) * 192 * fall;
          y = Math.sin(high) * 192 + (Math.sin(low) - Math.sin(high)) * 192 * fall * fall;
        }
        const stuck = wall + drum;
        x += (Math.cos(stuck) * 212 - x) * press;
        y += (Math.sin(stuck) * 212 - y) * press;
        const [floorX, floorY] = heap(i); // 덜 들릴수록 쌓이는 자리에 가깝다. 드럼을 세울 때 튀지 않고 내려앉게 한다
        x = floorX + (x - floorX) * lift;
        y = floorY + (y - floorY) * lift;
        item.position.set(x, y, deep);
        item.rotation.set(p * 3 * (1 - press) * lift, i, Math.atan2(x, -y) * lift); // 바닥에서 0, 벽을 따라 기운다
      });
    },
    /** 멈춰 있을 때는 바닥에 쌓인다 */
    rest() {
      items.forEach((item, i) => {
        item.position.set(...heap(i), item.userData.deep);
        item.rotation.set(0, i, 0);
      });
    },
  };
}

export function makeWater() {
  const mesh = new THREE.Mesh(new THREE.BufferGeometry(), new THREE.MeshPhysicalMaterial({
    color: "#5fb0cf", roughness: 0.08, transparent: true, opacity: 0.42, side: THREE.DoubleSide, depthWrite: false,
  }));
  mesh.raycast = () => {};
  let shown = -1;
  return {
    mesh,
    /** 통 바닥에서 height(mm)만큼 채운다 */
    level(height) {
      mesh.visible = height > 4;
      if (!mesh.visible || Math.abs(height - shown) < 1.5) return;
      shown = height;
      const radius = 291;
      const half = Math.acos(THREE.MathUtils.clamp((radius - height) / radius, -1, 1));
      const shape = new THREE.Shape().absarc(0, 0, radius, -Math.PI / 2 - half, -Math.PI / 2 + half, false);
      mesh.geometry.dispose();
      mesh.geometry = place(slab(shape, 440, 0, 48), 0, 0, -200);
    },
  };
}
