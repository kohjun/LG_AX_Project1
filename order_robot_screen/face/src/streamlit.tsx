// Streamlit(st.components.v2)이 부르는 함수. 모아 보기(gallery)도 같은 함수를 부른다. 내보내는 것은 이 함수 하나다.
//
// 화면이 바뀔 때마다 다시 불리지만 React는 한 번만 올리고, 그 뒤로는 다시 그리기만 한다(.wrap의 data-mounts가 "1"로 남는다).
// 누른 곳은 .wrap에 단 듣는 귀 하나가 받는다. React의 무대든 BUILD 01의 무대든 버튼에 적힌 일(act)을 그대로 보낸다.
// React를 올리지 못하거나 React가 통째로 멈추면 React 없이 BUILD 01의 무대를 놓는다. 빈 화면은 없다.

import { flushSync } from 'react-dom'
import { createRoot, type Root } from 'react-dom/client'
import { reason } from './check.ts'
import { Face } from './Face.tsx'
import { facts } from './facts.ts'
import { fit } from './fit.ts'
import { VERSION, type Data, type Drawn } from './types.ts'
import './face.css'

type Host = HTMLElement | ShadowRoot

/** Streamlit이 넘겨주는 것 가운데 여기서 쓰는 것 */
export type Args = {
  data: Data
  parentElement: Host
  setTriggerValue: (name: string, value: unknown) => void // 한 번 일어난 일(touch)
  setStateValue: (name: string, value: unknown) => void // 남아 있는 값(drawn)
  name?: string
  key?: string
}

type Kept = {
  wrap: HTMLElement
  root: Root | null // null이면 React 없이 BUILD 01의 무대를 놓아 둔 것이다
  args: Args // 가장 최근에 받은 것
  told: string // 마지막으로 알린 것. 같은 것을 두 번 알리지 않는다
  pressed: (event: Event) => void
  unfit: (() => void) | null // React 없이 놓은 무대를 맞추던 것
}

// 끼워 넣는 곳(parentElement)마다 하나. Streamlit은 화면이 바뀔 때 치우는 함수를 부르지 않고 이 함수만 다시 부른다
const kept = new WeakMap<Host, Kept>()

function face(args: Args): () => void {
  const host = args.parentElement
  try {
    if (kept.has(host) && !host.contains(kept.get(host)!.wrap)) close(host) // 그리던 칸(.wrap)이 사라졌다. 새 칸에 다시 올린다
    const entry = kept.get(host) ?? open(host, args)
    entry.args = args
    const root = (entry.root ??= mount(host, entry))
    // 돌아가기 전에 다 그리고 살핀다. 처음 그릴 때에도 빈 화면이 한 번도 보이지 않게
    flushSync(() => root.render(<Face data={args.data} onDrawn={(drawn) => tell(entry, drawn)} />))
  } catch (error) {
    plain(host, args, error)
  }
  return () => close(host)
}

/** 처음 불렸을 때. .wrap을 찾고 듣는 귀를 단다 */
function open(host: Host, args: Args): Kept {
  let wrap = host.querySelector<HTMLElement>('.wrap')
  if (!wrap) {
    wrap = document.createElement('div')
    wrap.className = 'wrap'
    host.appendChild(wrap)
  }
  wrap.classList.add('face2') // view.css()의 색과 모양은 모두 .face2 아래에 적혀 있다
  const entry: Kept = {
    wrap,
    root: null,
    args,
    told: '',
    unfit: null,
    pressed: (event) => {
      const target = event.target
      const button = target instanceof Element ? target.closest('button[data-act]') : null
      if (button) entry.args.setTriggerValue('touch', { act: button.getAttribute('data-act'), at: Date.now() })
    },
  }
  wrap.addEventListener('click', entry.pressed)
  kept.set(host, entry)
  return entry
}

/** React를 올린다. 올린 횟수를 .wrap에 적어 둔다 */
function mount(host: Host, entry: Kept): Root {
  entry.unfit?.()
  entry.unfit = null
  const root = createRoot(entry.wrap, {
    // Guard도 못 잡은 것. React는 이때 그린 것을 모두 지운다. 지우기를 마친 바로 뒤, 화면에 나오기 전에 BUILD 01의 무대를 놓는다
    onUncaughtError: (error) => queueMicrotask(() => plain(host, entry.args, error)),
  })
  entry.wrap.dataset.mounts = String(Number(entry.wrap.dataset.mounts ?? 0) + 1)
  return root
}

/** 누가 그렸는지 Python에 알린다 */
function tell(entry: Kept, drawn: Drawn): void {
  const text = JSON.stringify(drawn)
  if (text === entry.told) return
  entry.told = text
  entry.args.setStateValue('drawn', drawn)
}

/** React 없이 BUILD 01의 무대를 놓고 창에 맞춘다. 여기서는 멈추지 않는다 */
function plain(host: Host, args: Args, error: unknown): void {
  try {
    const entry = kept.get(host)
    const wrap = entry?.wrap ?? host.querySelector<HTMLElement>('.wrap')
    if (!wrap) return
    // React를 먼저 내린다. 내리지 않고 두면 React가 나중에 .wrap을 비울 수 있다
    const root = entry?.root
    if (entry) entry.root = null
    try {
      root?.unmount()
    } catch {
      // 이미 내려갔다
    }
    entry?.unfit?.()
    const data = args.data
    wrap.innerHTML = typeof data?.stage === 'string' ? data.stage : ''
    const stage = wrap.firstElementChild
    const unfit = stage instanceof HTMLElement
      ? fit(wrap, stage, data?.view?.stage?.w ?? 0, data?.view?.stage?.h ?? 0, data?.bare === true)
      : null
    if (entry) entry.unfit = unfit
    const drawn: Drawn = { v: VERSION, sig: String(data?.sig ?? ''), by: 'build01', why: [`error:${reason(error)}`], font: 'unseen' }
    if (entry) tell(entry, drawn)
    else args.setStateValue('drawn', drawn)
  } catch {
    // 더 할 수 있는 것이 없다
  }
}

/** Streamlit이 이 화면을 치울 때 */
function close(host: Host): void {
  const entry = kept.get(host)
  if (!entry) return
  kept.delete(host)
  entry.unfit?.()
  entry.wrap.removeEventListener('click', entry.pressed)
  entry.root?.unmount()
}

// 그린 것에서 목록을 만드는 함수를 함께 내놓는다. 모아 보기와 순서 2의 재기가 같은 함수를 쓰도록
export default Object.assign(face, { facts })
