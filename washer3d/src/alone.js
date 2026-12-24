// 가상 세탁기 없이 모형만 보는 쪽. 조립과 분해, 속 보기, 문 열기를 해 볼 수 있다.
import { createViewer } from "./viewer.js";

const data = {
  intro: true, load_kg: 4, hour: 14, door_open: false, run: null, update: null,
  panel: { power: true, course: "normal", courses: [{ id: "normal", title: "표준", mine: false }], values: "40℃  헹굼 2번  탈수 1200" },
};
let heard = 0;
const viewer = createViewer(document.body, ({ name, text }) => {
  if (name === "door") data.door_open = !data.door_open;
  if (name === "say") data.said = { id: ++heard, text: `이렇게 들었어요: ${text}`, aloud: false };
  viewer.receive({ ...data, intro: false });
});
viewer.receive({ ...data });
globalThis.washer3d = viewer;
