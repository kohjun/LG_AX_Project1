// Streamlit 부품으로 쓰는 3D 세탁기.
import { mount } from "./mount.js";
import { createViewer } from "./viewer.js";

export default function washer(component) {
  return mount(component, "data-washer", "press", (host) => {
    const ui = { send: () => {} };
    Object.assign(ui, createViewer(host, (event) => ui.send(event)));
    globalThis.washer3d = ui; // 휴대폰 화면이 지금 몇 분째인지 물어본다
    return ui;
  });
}
