// 조작판의 글자와 표시창, 세제 서랍 앞판의 상표. 그림판(canvas)에 쓰거나 그림을 읽어 3D 면에 붙인다.
import * as THREE from "three";
import { BUTTONS, DIAL, DISPLAY, LOGO } from "./parts.js";

const FONT = "'LG EI Text','Noto Sans KR','Malgun Gothic','Apple SD Gothic Neo',sans-serif";
const WHITE = "#ffffff";
const SOFT = "#cfc8bc"; // 둘째 글
const TRACK = "#3a3735"; // 가름선과 막대 바탕
const LIVE = "#fd312e"; // 살아 있다는 점과 진행 막대에만 쓴다. 글자는 이 색으로 쓰지 않는다
const STATES = {
  INITIAL: "대기 중", RUNNING: "세탁 중", RINSING: "헹굼 중", SPINNING: "탈수 중", RESERVED: "기다리는 중",
  END: "끝났어요", PAUSE: "멈춤", ERROR: "안전 멈춤",
};
const TURNING = ["RUNNING", "RINSING", "SPINNING"]; // 도는 중에는 첫 글 앞에 점을 찍는다

export function clock(hour, minute) {
  const now = hour * 60 + Math.floor(minute);
  return `${String(Math.floor(now / 60) % 24).padStart(2, "0")}:${String(now % 60).padStart(2, "0")}`;
}

/** 기다린 시간을 말로. 12초면 "12초째", 65초면 "1분 5초째" */
const waited = (seconds) => (seconds < 60 ? `${seconds}초째` : `${Math.floor(seconds / 60)}분 ${seconds % 60}초째`);

function sheet(width, height, scale) {
  const canvas = document.createElement("canvas");
  canvas.width = width * scale;
  canvas.height = height * scale;
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  const pen = canvas.getContext("2d");
  pen.scale(scale, scale);
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(width, height), new THREE.MeshBasicMaterial({ map: texture, transparent: true, toneMapped: false }));
  mesh.raycast = () => {};
  return { pen, texture, mesh };
}

/** 버튼 위의 이름. 조작판에 붙어 함께 움직인다. */
export function makeLabels() {
  const [w, h] = [470, 115];
  const { pen, texture, mesh } = sheet(w, h, 5);
  mesh.position.set(-115 + w / 2, 855 + h / 2, 364.6);
  const at = (x, y) => [x + 115, 970 - y];
  pen.textAlign = "center";
  pen.fillStyle = "#f0ece4";
  pen.font = `600 8.5px ${FONT}`;
  for (const [, name, x, y] of BUTTONS) pen.fillText(name, ...at(x, y + 13.5));
  pen.fillText("코스", ...at(DIAL[0], DIAL[1] + 41));
  return { mesh, texture };
}

/** 버튼 위에 찍힌 그림 */
export function makeMark(press) {
  const { pen, texture, mesh } = sheet(30, 17, 8);
  pen.strokeStyle = pen.fillStyle = press === "start" ? WHITE : "#000000"; // 시작 단추만 바탕이 짙다
  pen.lineWidth = 1.5;
  pen.lineCap = "round";
  pen.translate(15, 8.5);
  pen.beginPath();
  if (press === "power") {
    pen.arc(0, 0.6, 4.4, -Math.PI * 0.32, Math.PI * 1.32);
    pen.moveTo(0, -5.4);
    pen.lineTo(0, -0.8);
    pen.stroke();
  } else if (press === "mic") {
    pen.roundRect(-2.3, -6.4, 4.6, 8, 2.3);
    pen.fill();
    pen.beginPath();
    pen.arc(0, -1.6, 4.9, Math.PI * 0.08, Math.PI * 0.92);
    pen.moveTo(0, 3.3);
    pen.lineTo(0, 6);
    pen.moveTo(-2.6, 6);
    pen.lineTo(2.6, 6);
    pen.lineWidth = 1.2;
    pen.stroke();
  } else if (press === "start") {
    pen.moveTo(-7, -4.4);
    pen.lineTo(0, 0);
    pen.lineTo(-7, 4.4);
    pen.fill();
    pen.fillRect(3, -4.4, 2, 8.8);
    pen.fillRect(6.6, -4.4, 2, 8.8);
  } else {
    pen.textAlign = "center";
    pen.textBaseline = "middle";
    pen.font = `700 9px ${FONT}`;
    pen.fillText({ temp: "℃", rinse: "회", spin: "rpm", mine: "내" }[press], 0, 0.6);
  }
  return { mesh, texture };
}

/** 세제 서랍 앞판에 인쇄한 상표. 그림(texture)의 가로세로 비율 그대로, 정한 자리(LOGO)에 들어가는 가장 큰 크기로 세운다.
 *  빛을 받지 않는 재질이라 그림의 색이 그대로 나오고, 그림자도 지지 않는다. 누르는 줄은 지나가서 뒤의 서랍이 잡힌다. */
export function makeLogo(texture) {
  const [x, y, wide, tall] = LOGO;
  const { width, height } = texture.image;
  const high = Math.min(tall, (wide * height) / width);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 8;
  texture.premultiplyAlpha = true; // 비침을 미리 곱해 올린다. 그러지 않으면 작게 그릴 때 투명한 자리의 검정이 섞여 흰 글자가 회색이 된다
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry((high * width) / height, high), new THREE.MeshBasicMaterial({
    map: texture, transparent: true, toneMapped: false, blending: THREE.CustomBlending, blendSrc: THREE.OneFactor, blendDst: THREE.OneMinusSrcAlphaFactor,
  }));
  mesh.position.set(x, y, 366.4); // 앞판의 앞면(z 366)에 붙인다
  mesh.raycast = () => {};
  return mesh;
}

/** front(세제 서랍)에 상표를 찍는다. 부품을 더하는 것이 아니라 서랍에 붙어 함께 움직이는 그림 한 장이다.
 *  url은 build.mjs가 묶어 넣은 그림이다. 그림이 없으면(빈 글) 아무것도 붙이지 않는다. 빈 네모나 글자로 대신하지도 않는다.
 *  그림을 다 읽어 붙이고 나면 done(붙인 것)을 부른다. read는 그림을 읽는 것으로, 시험에서 바꿔 끼운다. */
export function printLogo(front, url, done = () => {}, read = (from, loaded) => new THREE.TextureLoader().load(from, loaded)) {
  if (!url) return;
  read(url, (texture) => {
    const mesh = makeLogo(texture);
    front.add(mesh);
    done(mesh);
  });
}

export function makeDisplay() {
  const [x, y, w, h] = DISPLAY;
  const { pen, texture, mesh } = sheet(w - 4, h - 4, 6);
  mesh.position.set(x + w / 2, y + h / 2, 360.4);
  let last = "";
  return {
    mesh,
    texture,
    draw(view) {
      const key = JSON.stringify(view);
      if (key === last) return;
      last = key;
      const [W, H] = [w - 4, h - 4];
      pen.clearRect(0, 0, W, H);
      if (!view.power && !view.listen && !view.work) return void (texture.needsUpdate = true);
      const text = (value, left, base, size, color = WHITE, weight = 600, align = "left") => {
        pen.font = `${weight} ${size}px ${FONT}`;
        pen.fillStyle = color;
        pen.textAlign = align;
        let shown = String(value);
        const room = align === "left" ? W - left - 6 : left - 6;
        while (pen.measureText(shown).width > room && shown.length > 2) shown = `${shown.slice(0, -2)}…`;
        pen.fillText(shown, left, base);
      };
      /** 지금 살아 있는 일의 글. 앞에 점을 찍고 글은 그만큼 민다. */
      const alive = (value, base, size) => {
        pen.fillStyle = LIVE;
        pen.beginPath();
        pen.arc(9.6, base - size * 0.36, 2.6, 0, Math.PI * 2);
        pen.fill();
        text(value, 16, base, size);
      };
      if (view.listen) {
        alive("듣고 있어요", 22, 13);
        text(view.listen.text || "말해 주세요", 7, 41, 10.5);
        text("다 말했으면 말하기를 한 번 더 눌러요", 7, 57, 8.5, SOFT, 400);
      } else if (view.work) {
        alive("말씀을 살펴보고 있어요", 22, 12);
        text(view.work.text, 7, 41, 10.5);
        text(`${view.work.seconds ? `${waited(view.work.seconds)}. ` : ""}답은 휴대폰에도 와요`, 7, 57, 8.5, SOFT, 400);
      } else if (view.update) {
        text(view.update.done ? view.update.after : view.update.title, 7, 22, 13);
        text(view.update.course, 7, 40, 10, SOFT);
        pen.fillStyle = TRACK;
        pen.fillRect(7, 48, W - 14, 4);
        pen.fillStyle = LIVE;
        pen.fillRect(7, 48, (W - 14) * view.update.share, 4);
      } else {
        if (TURNING.includes(view.state)) alive(view.course, 19, 13);
        else text(view.course, 7, 19, 13);
        const left = Math.max(0, Math.ceil(view.left));
        text(view.running ? `${Math.floor(left / 60)}:${String(left % 60).padStart(2, "0")}` : clock(view.hour, view.minute), W - 7, 42, 22, WHITE, 700, "right");
        text(STATES[view.state] ?? view.state, 7, 38, 10, SOFT);
        pen.fillStyle = TRACK;
        pen.fillRect(7, 46, W - 14, 0.8);
        text(view.values, 7, 57, 8.5, SOFT, 400);
      }
      texture.needsUpdate = true;
    },
  };
}
