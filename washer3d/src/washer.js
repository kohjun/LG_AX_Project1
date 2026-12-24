import * as THREE from "three";
import { materials } from "./materials.js";
import { AXIS, HINGE, makeParts, STEPS } from "./parts.js";

const smooth = (t) => t * t * (3 - 2 * t);

/** 부품을 제자리에 끼운 세탁기. assemble(0)은 모두 분해, assemble(1)은 완성이다. */
export function buildWasher() {
  const m = materials();
  const root = new THREE.Group();
  const homes = { body: new THREE.Group(), tub: new THREE.Group(), drum: new THREE.Group(), door: new THREE.Group() };
  homes.tub.position.y = AXIS;
  homes.door.position.set(...HINGE);
  homes.tub.add(homes.drum);
  root.add(homes.body, homes.tub, homes.door);

  const parts = makeParts(m);
  STEPS.forEach((_, step) => {
    const mine = parts.filter((part) => part.step === step);
    mine.forEach((part, i) => {
      part.from = (step + (mine.length > 1 ? (i / (mine.length - 1)) * 0.45 : 0)) / STEPS.length;
      part.until = part.from + 0.55 / STEPS.length;
    });
  });
  for (const part of parts) {
    part.object.name = part.id;
    part.object.traverse((child) => { child.userData.part = part; });
    homes[part.home].add(part.object);
  }

  function assemble(t) {
    for (const part of parts) {
      const left = 1 - smooth(THREE.MathUtils.clamp((t - part.from) / (part.until - part.from), 0, 1));
      part.object.position.set(...part.pull).multiplyScalar(left);
      part.left = left;
    }
  }
  assemble(1);
  return { root, homes, parts, materials: m, assemble };
}
