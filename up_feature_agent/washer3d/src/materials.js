import * as THREE from "three";

const make = (color, metalness, roughness, more = {}) =>
  new THREE.MeshStandardMaterial({ color, metalness, roughness, side: THREE.DoubleSide, ...more });

/** 부품에 쓰는 재질. 실제 세탁기에서 그 부품을 만드는 재료를 따랐다. */
export function materials() {
  return {
    paint: make("#f5f3ef", 0.1, 0.45), // 칠한 강판
    face: make("#d9d2c7", 0.1, 0.5), // 앞판과 아래 덮개의 색
    zinc: make("#b9c0c2", 0.75, 0.42), // 도금 강판
    stainless: make("#d5dadb", 0.95, 0.24),
    steel: make("#8d9599", 0.9, 0.35),
    cast: make("#a9afb0", 0.7, 0.55), // 알루미늄 주물
    tub: make("#c3cbc9", 0, 0.62), // 유리섬유를 섞은 플라스틱
    plastic: make("#faf9f6", 0, 0.5),
    dark: make("#1d1b1a", 0.1, 0.42),
    black: make("#141211", 0.1, 0.55),
    rubber: make("#5d676b", 0, 0.88),
    concrete: make("#8f8d86", 0, 0.95),
    copper: make("#c4703a", 0.85, 0.35),
    core: make("#5c6266", 0.7, 0.5), // 규소 강판
    magnet: make("#3c3f42", 0.5, 0.5),
    brass: make("#c9a24a", 0.85, 0.35),
    board: make("#1f6b4a", 0.05, 0.55),
    red: make("#c2412f", 0, 0.55),
    blue: make("#2f6db5", 0, 0.55),
    yellow: make("#e3ac2d", 0, 0.55),
    start: make("#a50034", 0, 0.5), // 시작/멈춤 단추에만 쓴다
    glass: new THREE.MeshPhysicalMaterial({ color: "#eef0f0", roughness: 0.04, transparent: true, opacity: 0.22, side: THREE.DoubleSide, depthWrite: false }),
    smoke: new THREE.MeshPhysicalMaterial({ color: "#2b2a2c", roughness: 0.05, transparent: true, opacity: 0.26, side: THREE.DoubleSide, depthWrite: false }),
    screen: make("#0b0b0c", 0.1, 0.2),
  };
}
