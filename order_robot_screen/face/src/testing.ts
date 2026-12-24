// JS 시험이 함께 쓰는 것. 시험 파일(*.test.ts, *.test.tsx)만 가져다 쓰고, 묶어서 내보내는 것(dist)에는 들어가지 않는다.
//
//     fixtures()   Python이 적어 둔 화면들(src/fixtures/views.json). 브라우저가 받는 것 그대로다
//     host()       Streamlit이 끼워 넣는 곳과 같은 모양의 자리. 무엇을 알렸고 무엇을 눌렀는지 적어 둔다
//     pieces(view) view의 조각을 그리는 차례대로
//     Watcher      ResizeObserver를 대신하는 것. jsdom에는 없다

import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import type { Args } from './streamlit.tsx'
import type { Data, Drawn, Icons, Piece, View } from './types.ts'

export type Page = { name: string; data: Data }
export type Fixtures = { v: number; fields: Record<string, string[]>; parts: string[]; icons: Icons; pages: Page[] }

let read: Fixtures | undefined

/** 화면 묶음. 한 번만 읽는다. 얼려 두었으므로 시험이든 소스든 고치려 들면 그 자리에서 멈춘다.
 *  고쳐서 써 볼 때는 structuredClone으로 베낀 것을 고친다 */
export function fixtures(): Fixtures {
  read ??= freeze(JSON.parse(source('fixtures/views.json')) as Fixtures)
  return read
}

/** src 아래의 파일을 글로 읽는다 */
export function source(name: string): string {
  return readFileSync(fileURLToPath(new URL(name, import.meta.url)), 'utf8')
}

function freeze<T>(value: T): T {
  if (typeof value === 'object' && value !== null && !Object.isFrozen(value)) {
    Object.freeze(value)
    for (const inner of Object.values(value)) freeze(inner)
  }
  return value
}

export type Touch = { act: unknown; at: unknown }

export type Host = {
  shadow: ShadowRoot
  wrap: HTMLElement
  drawn: Drawn[] // 알린 것(setStateValue "drawn")
  touched: Touch[] // 누른 것(setTriggerValue "touch")
  names: string[] // 알리거나 누를 때 쓴 이름. 차례대로
  args: (data: Data) => Args
  /** React가 그린 무대. 없으면 null */
  stage: () => HTMLElement | null
  /** BUILD 01의 무대. 없으면 null */
  old: () => HTMLElement | null
}

/** Streamlit이 끼워 넣는 곳. 그림자 뿌리 안에 div > [div(넘긴 html), style(넘긴 css)]가 있다.
 *  넘긴 html은 views/face.py의 것과 같다. 무대를 감싼 칸에는 face2가 붙어 있어야 한다 */
export function host(css = ''): Host {
  const outer = document.createElement('div')
  document.body.appendChild(outer)
  const shadow = outer.attachShadow({ mode: 'open' })
  shadow.innerHTML = '<div><div><div class="wrap face2"></div></div><style></style></div>'
  shadow.querySelector('style')!.textContent = css
  const drawn: Drawn[] = []
  const touched: Touch[] = []
  const names: string[] = []
  return {
    shadow,
    wrap: shadow.querySelector<HTMLElement>('.wrap')!,
    drawn,
    touched,
    names,
    args: (data) => ({
      data,
      parentElement: shadow,
      setStateValue: (name, value) => {
        names.push(name)
        drawn.push(value as Drawn)
      },
      setTriggerValue: (name, value) => {
        names.push(name)
        touched.push(value as Touch)
      },
    }),
    stage: () => shadow.querySelector<HTMLElement>('main.stage2'),
    old: () => shadow.querySelector<HTMLElement>('#stage'),
  }
}

/** ResizeObserver를 대신한다. 지켜보는 중인 것을 세고, 크기가 바뀐 것처럼 부를 수 있다 */
export class Watcher {
  static live = new Set<Watcher>()

  /** 칸의 크기가 바뀌었다고 알린다 */
  static fire(): void {
    for (const watcher of [...Watcher.live]) watcher.call()
  }

  call: () => void

  constructor(call: () => void) {
    this.call = call
  }

  observe(): void {
    Watcher.live.add(this)
  }

  unobserve(): void {
    Watcher.live.delete(this)
  }

  disconnect(): void {
    Watcher.live.delete(this)
  }
}

export type Zone = 'say' | 'area' | 'pager' | 'bar'

/** 틀이 놓은 덩어리 하나. run은 부품이 놓이는 곳에서 몇 번째 묶음인가, role은 쪽 넘기기에서의 자리 */
export type Root = { zone: Zone; node: Piece; run?: number; role?: 'prev' | 'next' | 'count' }

/** 틀이 놓은 덩어리를 놓은 차례대로. 건네는 말, 부품의 줄들, 쪽 넘기기(이전, 다음, 쪽수), 잠긴 줄(버튼들, 합계) */
export function roots(view: View): Root[] {
  const out: Root[] = []
  if (view.say) out.push({ zone: 'say', node: view.say })
  view.area.forEach((run, n) => {
    for (const node of run.blocks) out.push({ zone: 'area', node, run: n })
  })
  if (view.pager) {
    if (view.pager.prev) out.push({ zone: 'pager', node: view.pager.prev, role: 'prev' })
    if (view.pager.next) out.push({ zone: 'pager', node: view.pager.next, role: 'next' })
    out.push({ zone: 'pager', node: view.pager.count, role: 'count' })
  }
  out.push({ zone: 'bar', node: view.bar.buttons })
  if (view.bar.total) out.push({ zone: 'bar', node: view.bar.total })
  return out
}

/** 조각의 속에 든 조각들. 그리는 차례대로 */
export function inside(node: Piece): Piece[] {
  switch (node.k) {
    case 'box':
      return [node.child]
    case 'row':
    case 'col':
    case 'cols':
      return node.children
    case 'split':
      return [node.left, node.right]
    case 'lead':
      return [node.first, node.rest]
    default:
      return []
  }
}

/** 조각과 그 속의 모든 조각. 그리는 차례대로(자기가 먼저, 속이 그다음) */
export function* within(node: Piece): Generator<Piece> {
  yield node
  for (const inner of inside(node)) yield* within(inner)
}

/** view의 모든 조각. 그리는 차례대로 */
export function pieces(view: View): Piece[] {
  return roots(view).flatMap((root) => [...within(root.node)])
}

/** 그 종류의 조각만 */
export function only<K extends Piece['k']>(view: View, kind: K): Extract<Piece, { k: K }>[] {
  return pieces(view).filter((node): node is Extract<Piece, { k: K }> => node.k === kind)
}

/** Python의 str.split()이 빈칸으로 치는 글자들(유니코드 번호). core/view.py가 글에서 빼는 것이 이것이다 */
export const BLANKS: ReadonlySet<number> = new Set([
  0x9, 0xa, 0xb, 0xc, 0xd, 0x1c, 0x1d, 0x1e, 0x1f, 0x20, 0x85, 0xa0, 0x1680,
  0x2000, 0x2001, 0x2002, 0x2003, 0x2004, 0x2005, 0x2006, 0x2007, 0x2008, 0x2009, 0x200a,
  0x2028, 0x2029, 0x202f, 0x205f, 0x3000,
])

/** 빈칸을 모두 뺀 글. facts.ts의 squeeze와 따로 적은 것이다. 시험이 스스로 답을 낼 때 쓴다 */
export function squeezed(text: string): string {
  return [...text].filter((letter) => !BLANKS.has(letter.codePointAt(0)!)).join('')
}

/** 쪽들을 고루 섞은 차례. 언제나 같은 차례가 나온다. 몇 쪽만 골라 볼 때 앞쪽의 비슷한 화면만 보지 않으려는 것이다 */
export function spread<T>(list: readonly T[]): T[] {
  const step = [37, 41, 43, 47, 53].find((prime) => list.length % prime !== 0) ?? 1
  return list.map((_, i) => list[(i * step) % list.length])
}
