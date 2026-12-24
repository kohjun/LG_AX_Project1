// Streamlit 부품으로 쓰는 휴대폰 화면.
import { mount } from "./mount.js";
import { createPhone } from "./phone.js";

export default function phone(component) {
  return mount(component, "data-phone", "act", (host) => {
    document.documentElement.lang = "ko"; // Streamlit은 페이지를 영어("en")라고 적는다. 화면 읽기 프로그램이 우리말로 읽고 줄이 낱말에서 바뀌게 한다
    const ui = createPhone(host);
    const dispose = ui.dispose;
    ui.dispose = () => {
      if (globalThis.upPhone === ui) delete globalThis.upPhone; // 그사이 새로 만든 휴대폰이 올라와 있으면 그대로 둔다
      dispose();
    };
    globalThis.upPhone = ui; // 세탁기 화면이 세탁기 마이크로 들은 말을 알려 준다
    return ui;
  });
}
