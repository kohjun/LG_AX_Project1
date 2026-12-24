// Streamlit은 값이 바뀔 때마다 부품의 함수를 다시 부른다. 그때마다 새로 만들지 않도록, 한 번 만든 것을 열쇠(key)로 찾아 다시 쓴다.
const live = new Map();
let presses = 0;
const mounted = Math.random().toString(36).slice(2, 8);

/** create(host)는 { send, receive, dispose }를 돌려준다. trigger는 파이썬에 알릴 때 쓰는 이름. */
export function mount(component, mark, trigger, create) {
  const { key, parentElement, data, setTriggerValue } = component;
  const host = parentElement.querySelector(`[${mark}]`);
  let made = live.get(key);
  if (made) clearTimeout(made.timer);
  if (!made || made.host !== host) {
    made?.ui.dispose();
    host.style.height = `${data.height}px`;
    made = { host, ui: create(host) };
    live.set(key, made);
  }
  made.ui.send = (event) => setTriggerValue(trigger, { ...event, id: `${mounted}-${++presses}` }); // id가 있어야 같은 것을 두 번 누른 것과 한 번 누른 것을 가린다
  made.ui.receive(data);
  return () => {
    made.timer = setTimeout(() => { // 값만 바뀐 것이면 곧 다시 불리므로 바로 치우지 않는다
      if (live.get(key) === made) live.delete(key);
      made.ui.dispose();
    }, 400);
  };
}
