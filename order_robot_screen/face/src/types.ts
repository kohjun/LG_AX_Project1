// Python(core/view.py)이 보내는 것의 모양. 여기 적힌 것과 view.py가 다르면 view.py가 옳다.
// 금액과 잠긴 것은 Python이 쓴 그대로다. 여기서는 만들지도, 더하지도, 다듬지도 않는다.

/** view의 판. core/view.py의 VERSION과 같아야 한다 */
export const VERSION = 1

/** 나무의 조각마다 들어가는 칸. 종류("k")는 뺐다. core/view.py의 FIELDS와 같아야 한다 */
export const FIELDS = {
  text: ['text', 'px', 'line', 'bold', 'fg', 'align', 'nowrap', 'where', 'lock', 'amount', 'owned'],
  icon: ['name', 'use', 'w', 'h', 'fg', 'label', 'cls', 'owned'],
  box: ['button', 'cls', 'pad', 'stretch', 'center', 'top', 'minW', 'minH', 'act', 'key', 'label', 'where', 'lock',
    'pointed', 'pointer', 'child'],
  row: ['gap', 'wrap', 'lineGap', 'children'],
  col: ['gap', 'center', 'children'],
  cols: ['gap', 'children'],
  split: ['gap', 'middle', 'stack', 'lineGap', 'left', 'right'],
  lead: ['gap', 'first', 'rest'],
} as const

/** 금액. (종류, 무엇, 값). 무엇은 종류에 따라 글자이거나 숫자다 */
export type Amount = [kind: string, what: string | number, value: number]

/** 글 하나. 줄은 브라우저가 나눈다 */
export type TextPiece = {
  k: 'text'
  text: string
  px: number // 글꼴 크기
  line: number // 한 줄의 높이
  bold: boolean
  fg: string // 색의 이름
  align: 'left' | 'center' | 'right'
  nowrap: boolean
  where: string
  lock: string
  amount: Amount | null
  owned: boolean // 버튼 안에 있는가
}

/** 그림 하나 */
export type IconPiece = {
  k: 'icon'
  name: string
  use: string // 그릴 그림. Data.icons의 이름
  w: number
  h: number
  fg: string
  label: string
  cls: string
  owned: boolean
}

/** 가리키는 화살표의 자리. 상자의 왼쪽 끝에서 dx만큼 */
export type PointerView = { at: 'gutter' | 'edge'; dx: number; w: number; h: number }

/** 상자. button이면 누를 곳이다 */
export type BoxPiece = {
  k: 'box'
  button: boolean
  cls: string // 모양의 이름들
  pad: [y: number, x: number]
  stretch: boolean
  center: boolean
  top: boolean
  minW: number
  minH: number
  act: string // 누르면 일어나는 일. 그대로 돌려보낸다
  key: string
  label: string
  where: string
  lock: string
  pointed: boolean
  pointer: PointerView | null
  child: Piece
}

export type RowPiece = { k: 'row'; gap: number; wrap: boolean; lineGap: number; children: Piece[] }
export type ColPiece = { k: 'col'; gap: number; center: boolean; children: Piece[] }
export type ColsPiece = { k: 'cols'; gap: number; children: Piece[] }
export type SplitPiece = { k: 'split'; gap: number; middle: boolean; stack: boolean; lineGap: number; left: Piece; right: Piece }
export type LeadPiece = { k: 'lead'; gap: number; first: Piece; rest: Piece }

/** 나무의 조각 */
export type Piece = TextPiece | IconPiece | BoxPiece | RowPiece | ColPiece | ColsPiece | SplitPiece | LeadPiece

/** 부품의 이름. core/spec.py의 PARTS와 같다 */
export type PartName =
  | 'menu_card' | 'menu_detail' | 'compare' | 'option_picker' | 'qty' | 'cart' | 'ask' | 'notice' | 'pager'
  | 'pay_methods' | 'split' | 'pay_wait' | 'receipt' | 'face'

/** 한 부품이 놓은 줄들. part는 설계서의 몇 번째 부품인가 */
export type Run = { part: number; name: PartName; blocks: Piece[] }

/** 쪽 넘기기. reserve는 폭을 정하는 세 낱말 */
export type PagerView = { prev: BoxPiece | null; next: BoxPiece | null; count: TextPiece; reserve: [string, string, string] }

/** 잠긴 줄 */
export type BarView = { buttons: RowPiece; total: BoxPiece | null }

/** 글꼴을 재 볼 글과 Python이 계산한 폭 */
export type Probe = { text: string; px: number; bold: boolean; w: number }

/** 화면에 놓인 것을 차례대로 적은 목록의 한 줄. core/view.py의 facts와 같은 모양이다 */
export type BoxFact = [kind: 'box' | 'button', cls: string, act: string, key: string, label: string, lock: string,
  where: string, pointed: boolean]
export type TextFact = [kind: 'text', text: string, where: string, lock: string, amount: Amount | null, fg: string,
  px: number, bold: boolean, align: string, owner: number]
export type IconFact = [kind: 'icon', name: string, fg: string, label: string, cls: string, owner: number]
export type Fact = BoxFact | TextFact | IconFact

/** 화면 하나. 자리(x, y)는 없다 */
export type View = {
  v: number
  screen: string
  lang: 'ko' | 'en'
  scale: number // 알려 주기만 한다. 여기서는 곱하지 않는다
  stage: { w: number; h: number }
  page: number
  pages: number
  center: boolean
  say: BoxPiece | null
  area: Run[]
  pager: PagerView | null
  bar: BarView
  need: string[]
  locked: string[]
  said: [kind: string, what: string, value: number][]
  short: string[]
  expect: Fact[] // 그린 것이 이 목록과 같아야 한다
  probe: Probe[]
}

/** 그림. 이름: [그림판 크기, 그림] */
export type Icons = Record<string, [box: string, shape: string]>

/** 브라우저가 받는 것. stage는 React가 그리지 못할 때 보여 줄 BUILD 01의 무대 */
export type Data = { view: View; icons: Icons; stage: string; sig: string; bare?: boolean }

export type Font = 'ok' | 'off' | 'unseen'

/** Python에 알리는 것. 누가 그렸고, React가 아니면 왜인가 */
export type Drawn = { v: number; sig: string; by: 'react' | 'build01'; why: string[]; font: Font }

// 위의 조각들이 FIELDS에 적힌 칸을 꼭 그만큼 가졌는지 형식 검사 때 본다
type Kind = keyof typeof FIELDS
type Listed<K extends Kind> = (typeof FIELDS)[K][number]
type Held<K extends Kind> = Exclude<keyof Extract<Piece, { k: K }>, 'k'>
type Same<A, B> = [A] extends [B] ? ([B] extends [A] ? true : false) : false
export const FIELDS_MATCH: { [K in Kind]: Same<Listed<K>, Held<K>> } = {
  text: true, icon: true, box: true, row: true, col: true, cols: true, split: true, lead: true,
}
