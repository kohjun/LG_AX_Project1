// 그린 것에서 만든 목록(facts)이 Python이 말한 것(view.expect)과 같은지, view가 달라지면 그것을 알아채는지 본다.
//
// 금액 규칙(R1): 금액과 잠긴 것은 Python이 쓴 글자 그대로 그려져야 한다. JS는 만들지도, 다듬지도, 차례를 바꾸지도 않는다.
// 모든 화면은 Streamlit이 부르는 함수(streamlit.tsx)를 거쳐 그린다. 그리기 전의 검사(check.ts)가 함께 도는 길이다.

import { beforeAll, describe, expect, it, vi } from 'vitest'
import { facts, firstDifference } from './facts.ts'
import face from './streamlit.tsx'
import { fixtures, host, inside, only, pieces, roots, spread, squeezed, Watcher, within, type Page } from './testing.ts'
import type { BoxPiece, Drawn, Fact, Piece, TextPiece, View } from './types.ts'

const all = fixtures()

beforeAll(() => {
  vi.stubGlobal('ResizeObserver', Watcher)
})

/** core/view.py의 facts_of를 그대로 옮긴 것. 시험이 view만 보고 스스로 답을 내려고 둔다.
 *  아래 시험이 모든 쪽에서 Python의 expect와 같은지 먼저 본다 */
function told(view: View): Fact[] {
  const out: Fact[] = []
  const go = (node: Piece | null, owner = -1): void => {
    if (node === null) return
    if (node.k === 'text') {
      out.push(['text', squeezed(node.text), node.where, node.lock, node.amount, node.fg, node.px, node.bold, node.align, owner])
    } else if (node.k === 'icon') {
      out.push(['icon', node.name, node.fg, node.label, node.cls, owner])
    } else if (node.k === 'box') {
      const index = out.length
      out.push([node.button ? 'button' : 'box', node.cls, node.act, node.key, node.label, node.lock, node.where, node.pointed])
      go(node.child, node.button ? index : owner)
      if (node.pointer) out.push(['icon', 'point', 'ink', '', '', -1]) // 화살표는 상자의 속을 다 그린 뒤에. 어느 버튼에도 들지 않는다
    } else {
      for (const inner of inside(node)) go(inner, owner)
    }
  }
  go(view.say)
  for (const run of view.area) for (const block of run.blocks) go(block)
  if (view.pager) for (const node of [view.pager.prev, view.pager.next, view.pager.count]) go(node)
  out.push(['box', 'bar', '', '', '', '', '', false]) // 잠긴 줄의 바탕
  go(view.bar.buttons)
  go(view.bar.total)
  return out
}

/** 값과 종류가 모두 같은가. 92와 "92", 3과 "3"은 다르다 */
function same(a: unknown, b: unknown): boolean {
  if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((each, i) => same(each, b[i]))
  return a === b
}

/** 두 목록이 처음으로 달라지는 자리. 같으면 -1. 소스의 firstDifference와 따로 적은 것이다 */
function differsAt(a: Fact[], b: Fact[]): number {
  for (let i = 0; i < Math.min(a.length, b.length); i++) if (!same(a[i], b[i])) return i
  return a.length === b.length ? -1 : Math.min(a.length, b.length)
}

/** BUILD 01의 무대(Python이 그린 HTML)를 읽어 들인 것 */
function build01(html: string): HTMLElement {
  const holder = document.createElement('div')
  holder.innerHTML = html
  expect(holder.children.length).toBe(1)
  return holder.children[0] as HTMLElement
}

describe('every fixture page', () => {
  // 모든 쪽을 한 번씩, Streamlit이 부르는 함수로 같은 자리에 그린다. 아래 시험들은 그때 본 것을 따진다.
  // 시험마다 다시 그리면 오래 걸려서 한 번에 본다. 한 쪽도 빼지 않는다
  const wrong = { facts: [] as string[], build01: [] as string[], money: [] as string[], words: [] as string[] }
  const seen = { pages: 0, amounts: 0, labels: 0, mounts: '' }

  /** 그린 것의 목록이 Python의 기대와 같고, 그리기 전의 검사도 같은 답을 냈는가 */
  function expected(page: Page, stage: HTMLElement, report: Drawn | undefined): void {
    const { view, sig } = page.data
    const at = differsAt(facts(stage), view.expect)
    if (at >= 0) wrong.facts.push(`${page.name}: fact ${at} differs`)
    if (firstDifference(facts(stage), view.expect) !== -1) wrong.facts.push(`${page.name}: the check itself sees a difference`)
    // jsdom에는 크기가 없어서 넘침과 글꼴은 못 본다(unseen)
    if (!report || report.v !== 1 || report.sig !== sig || report.by !== 'react' || report.why.length !== 0 || report.font !== 'unseen') {
      wrong.facts.push(`${page.name}: reported ${JSON.stringify(report)}`)
    }
  }

  /** BUILD 01의 무대는 Python이 Item에서 바로 그린 것이다. view를 거치지 않은 다른 길이므로 서로 견줄 만하다 */
  function likeBuild01(page: Page, mine: HTMLElement, old: HTMLElement): void {
    const bad = (what: string): number => wrong.build01.push(`${page.name}: ${what}`)
    const buttons = (root: Element): string => JSON.stringify([...root.querySelectorAll('button')].map((el) => [el.getAttribute('data-act'), el.getAttribute('data-key'), el.getAttribute('aria-label'), el.getAttribute('type')]))
    if (buttons(mine) !== buttons(old)) bad('the buttons differ')
    const words = (root: Element, selector: string): string => squeezed([...root.querySelectorAll(selector)].map((el) => el.textContent).join(''))
    if (words(mine, '[data-k="text"]') !== words(old, '.t')) bad('the words differ')
    if (mine.querySelectorAll('svg[data-k="icon"]').length !== old.querySelectorAll('svg.i').length) bad('the number of pictures differs')
    // BUILD 01은 모양이 없는 상자를 그리지 않는다
    const shaped = [...mine.querySelectorAll('[data-k="box"], [data-k="button"]')].filter((el) => el.tagName === 'BUTTON' || el.getAttribute('data-cls') !== '')
    if (shaped.length !== old.querySelectorAll('.b').length) bad('the number of boxes differs')
    // 읽어 주지 않는 글(버튼 안의 글)과 읽어 주는 그림의 이름도 같다
    if (words(mine, '[data-k="text"][aria-hidden="true"]') !== words(old, '.t[aria-hidden="true"]')) bad('the words hidden from readers differ')
    const named = (root: Element): string => JSON.stringify([...root.querySelectorAll('svg[role="img"]')].map((el) => el.getAttribute('aria-label')))
    if (named(mine) !== named(old)) bad('the named pictures differ')
    for (const key of ['lang', 'data-page', 'data-pages']) if (mine.getAttribute(key) !== old.getAttribute(key)) bad(`${key} differs`)
    if (mine.getAttribute('data-screen') !== old.getAttribute('class')) bad('the screen kind differs')
  }

  /** 금액의 글과 꼬리표, 금액이 든 버튼의 이름이 Python이 쓴 그대로인가 */
  function moneyAsWritten(page: Page, stage: HTMLElement, old: HTMLElement): void {
    const { view } = page.data
    const bad = (what: string): number => wrong.money.push(`${page.name}: ${what}`)
    const texts = only(view, 'text')
    const drawn = [...stage.querySelectorAll('[data-k="text"]')]
    if (drawn.length !== texts.length) bad(`${texts.length} texts drawn as ${drawn.length}`)
    const written = [...old.querySelectorAll('.t')].map((el) => el.textContent)
    texts.forEach((node, i) => {
      const el = drawn[i]
      if (node.amount === null) {
        if (el?.hasAttribute('data-amount')) bad(`${node.text} is marked as money`)
        return
      }
      seen.amounts += 1
      // 금액의 글은 한 덩어리 그대로다. 쪼개지도, 감싸지도, 고쳐 쓰지도 않는다
      if (!el || el.childNodes.length !== 1 || el.firstChild!.nodeType !== 3 || el.firstChild!.nodeValue !== node.text) {
        bad(`${node.text} is drawn as ${JSON.stringify(el?.innerHTML)}`)
        return
      }
      if (!written.includes(node.text)) bad(`${node.text} is not a string of the BUILD 01 stage`)
      // 금액의 꼬리표는 Python이 보낸 (종류, 무엇, 값) 그대로. 숫자는 숫자로, 글자는 글자로
      const tag = el.getAttribute('data-amount')
      if (tag !== JSON.stringify(node.amount)) bad(`${node.text} is tagged ${tag}`)
      else if (!same(JSON.parse(tag), node.amount)) bad(`the tag of ${node.text} lost its types`)
    })
    // 버튼의 이름에도 금액이 들어 있다("김치찌개, 9,000원, ..."). 그것도 그대로다
    const buttons = only(view, 'box').filter((node) => node.button)
    const names = [...stage.querySelectorAll('button')].map((el) => el.getAttribute('aria-label'))
    seen.labels += buttons.length
    if (!same(names, buttons.map((node) => node.label))) bad('a button name differs')
    if (stage.getAttribute('data-said') !== JSON.stringify(view.said)) bad(`said is written as ${stage.getAttribute('data-said')}`)
  }

  /** 무대에 적힌 글자가 view의 글을 그리는 차례대로 이어 붙인 것과 같은가. 한 글자도 더 없고 덜 없다 */
  function nothingMore(page: Page, stage: HTMLElement): void {
    const { view } = page.data
    // 쪽 넘기기에는 폭을 잡아 두는 세 낱말이 먼저 온다(보이지 않는다)
    let want = ''
    let reserved = false
    for (const root of roots(view)) {
      if (root.zone === 'pager' && !reserved) {
        want += view.pager!.reserve.join('')
        reserved = true
      }
      for (const node of within(root.node)) if (node.k === 'text') want += node.text
    }
    if (stage.textContent !== want) wrong.words.push(page.name)
  }

  beforeAll(() => {
    const h = host()
    for (const page of all.pages) {
      face(h.args(page.data))
      seen.pages += 1
      const stage = h.stage()
      if (!stage || h.old()) {
        for (const list of Object.values(wrong)) list.push(`${page.name}: React did not draw it`)
        continue
      }
      const old = build01(page.data.stage)
      expected(page, stage, h.drawn.at(-1))
      likeBuild01(page, stage, old)
      moneyAsWritten(page, stage, old)
      nothingMore(page, stage)
    }
    seen.mounts = h.wrap.dataset.mounts ?? ''
  })

  it('React draws every fixture page with the facts Python expects', () => {
    expect(wrong.facts.slice(0, 12)).toEqual([])
    expect(seen.pages).toBe(all.pages.length) // 한 쪽도 빼지 않는다
    expect(seen.pages).toBeGreaterThan(400)
    expect(seen.mounts).toBe('1') // 그 모든 쪽을 한 번 올린 React가 같은 자리에서 고쳐 그렸다
  })

  it('the copy of facts_of kept in this file agrees with Python on every page', () => {
    const differs = all.pages.filter((page) => differsAt(told(page.data.view), page.data.view.expect) !== -1).map((page) => page.name)
    expect(differs).toEqual([])
  })

  it('the React stage says what the BUILD 01 stage says: the same buttons, words, pictures and boxes', () => {
    expect(wrong.build01.slice(0, 12)).toEqual([])
    expect(seen.pages).toBe(all.pages.length)
  })

  it("money text is Python's string, character for character", () => {
    expect(wrong.money.slice(0, 12)).toEqual([])
    expect(seen.pages).toBe(all.pages.length)
    expect(seen.amounts).toBeGreaterThan(1000)
    expect(seen.labels).toBeGreaterThan(2000)
  })

  it('nothing is written on the stage that Python did not write', () => {
    expect(wrong.words.slice(0, 12)).toEqual([])
    expect(seen.pages).toBe(all.pages.length)
  })
})

const texts = (view: View): TextPiece[] => only(view, 'text')
const money = (view: View): TextPiece[] => texts(view).filter((node) => node.amount !== null)
const buttons = (view: View): BoxPiece[] => only(view, 'box').filter((node) => node.button)
const leaf = (node: Piece): boolean => node.k === 'text' || node.k === 'icon'
/** 나란히 놓인 조각들의 목록 모두. 부품의 줄들, 그리고 늘어놓는 조각의 속 */
const lists = (view: View): Piece[][] => [
  ...view.area.map((run) => run.blocks),
  ...pieces(view).flatMap((node) => (node.k === 'row' || node.k === 'col' || node.k === 'cols' ? [node.children] : [])),
]

/** 고칠 것을 찾았으면 고치고 true. 없으면 false */
function fix<T>(found: T | undefined, change: (found: T) => void): boolean {
  if (found === undefined) return false
  change(found)
  return true
}

// 이름: view를 고치는 일. 고쳤으면 true, 이 화면에 고칠 것이 없으면 false. 기대(expect)는 건드리지 않는다
const TAMPERS: Record<string, (view: View) => boolean> = {
  'a dropped leaf': (view) => fix(lists(view).find((list) => list.length > 1 && leaf(list.at(-1)!)), (list) => list.pop()),
  'a dropped block': (view) => fix(view.area.find((run) => run.blocks.length > 1), (run) => run.blocks.pop()),
  'a leaf drawn twice': (view) => fix(lists(view).find((list) => list.some(leaf)), (list) => list.push(structuredClone(list.find(leaf)!))),
  'a block drawn twice': (view) => fix(view.area[0], (run) => run.blocks.push(structuredClone(run.blocks[0]))),
  'a recoloured text': (view) => fix(texts(view)[0], (node) => (node.fg = node.fg === 'price' ? 'ink' : 'price')),
  'a recoloured icon': (view) => fix(only(view, 'icon')[0], (node) => (node.fg = node.fg === 'price' ? 'ink' : 'price')),
  'two neighbours that changed places': (view) => {
    return fix(lists(view).find((list) => list.length > 1 && JSON.stringify(list[0]) !== JSON.stringify(list[1])), (list) => list.splice(0, 2, list[1], list[0]))
  },
  'two runs that changed places': (view) => {
    if (view.area.length < 2 || JSON.stringify(view.area[0].blocks) === JSON.stringify(view.area[1].blocks)) return false
    view.area.splice(0, 2, view.area[1], view.area[0])
    return true
  },
  'two amounts whose words changed places': (view) => {
    const first = money(view)[0]
    return first !== undefined && fix(money(view).find((node) => node.text !== first.text), (other) => ([first.text, other.text] = [other.text, first.text]))
  },
  'two amounts whose tags changed places': (view) => {
    const first = money(view)[0]
    const differs = (node: TextPiece): boolean => JSON.stringify(node.amount) !== JSON.stringify(first.amount)
    return first !== undefined && fix(money(view).find(differs), (other) => ([first.amount, other.amount] = [other.amount, first.amount]))
  },
  'an amount tagged one off its words': (view) => fix(money(view)[0], (node) => (node.amount = [node.amount![0], node.amount![1], node.amount![2] + 1])),
  'an amount whose line number became a string': (view) => {
    return fix(money(view).find((node) => typeof node.amount![1] === 'number'), (node) => (node.amount = [node.amount![0], String(node.amount![1]), node.amount![2]]))
  },
  'an amount that lost its tag': (view) => fix(money(view)[0], (node) => (node.amount = null)),
  'one digit of an amount changed': (view) => {
    return fix(money(view).find((node) => /\d/.test(node.text)), (node) => (node.text = node.text.replace(/\d/, (digit) => (digit === '9' ? '8' : '9'))))
  },
  'a lock moved to another text': (view) => {
    const from = texts(view).find((node) => node.lock !== '')
    return from !== undefined && fix(texts(view).find((node) => node.lock === ''), (to) => {
      to.lock = from.lock
      from.lock = ''
    })
  },
  'a lock dropped from a box': (view) => fix(only(view, 'box').find((node) => node.lock !== ''), (node) => (node.lock = '')),
  'a button with another act': (view) => fix(buttons(view)[0], (node) => (node.act = `${node.act}!`)),
  'a button with another name': (view) => fix(buttons(view)[0], (node) => (node.label = `${node.label}!`)),
  'a button with another key': (view) => fix(buttons(view)[0], (node) => (node.key = `${node.key}!`)),
  'a button that became a plain box': (view) => fix(buttons(view)[0], (node) => (node.button = false)),
  'a box with another shape': (view) => fix(only(view, 'box')[0], (node) => (node.cls = `${node.cls} on`.trim())),
  'a box named for another place': (view) => fix(only(view, 'box')[0], (node) => (node.where = `${node.where}!`)),
  'a pointed box without its mark': (view) => fix(only(view, 'box').find((node) => node.pointed), (node) => (node.pointed = false)),
  'a pointed box without its arrow': (view) => fix(only(view, 'box').find((node) => node.pointer), (node) => (node.pointer = null)),
  'an arrow on a box nobody points at': (view) => fix(only(view, 'box').find((node) => !node.pointer), (node) => (node.pointer = { at: 'edge', dx: -15, w: 30, h: 42 })),
  'a text switched to bold or back': (view) => fix(texts(view)[0], (node) => (node.bold = !node.bold)),
  'a text one pixel larger': (view) => fix(texts(view)[0], (node) => (node.px += 1)),
  'a text aligned another way': (view) => fix(texts(view)[0], (node) => (node.align = node.align === 'left' ? 'right' : 'left')),
  'a text named for another place': (view) => fix(texts(view)[0], (node) => (node.where = `${node.where}!`)),
  'a text with one more letter': (view) => fix(texts(view)[0], (node) => (node.text = `${node.text}!`)),
  'an icon with another name': (view) => fix(only(view, 'icon')[0], (node) => (node.name = node.name === 'check' ? 'up' : 'check')),
  'an icon with another label': (view) => fix(only(view, 'icon')[0], (node) => (node.label = `${node.label}!`)),
  'an icon with another class': (view) => fix(only(view, 'icon')[0], (node) => (node.cls = node.cls === 'eyes' ? '' : 'eyes')),
  // 그리는 차례는 그대로 두고, 버튼의 마지막 조각만 버튼 밖 바로 뒤로 꺼낸다. 품은 버튼의 번호(owner)만 달라진다
  'a leaf that left its button': (view) => {
    for (const list of lists(view)) {
      for (const [at, node] of list.entries()) {
        if (node.k !== 'box' || !node.button || node.pointer || (node.child.k !== 'row' && node.child.k !== 'col')) continue
        if (node.child.children.length < 2 || !leaf(node.child.children.at(-1)!)) continue
        list.splice(at + 1, 0, node.child.children.pop()!)
        return true
      }
    }
    return false
  },
  'the say strip taken away': (view) => {
    if (view.say === null) return false
    view.say = null
    return true
  },
  'the total taken off the bar': (view) => {
    if (view.bar.total === null) return false
    view.bar.total = null
    return true
  },
  'the next-page arrow taken away': (view) => {
    if (!view.pager?.next) return false
    view.pager.next = null
    return true
  },
  'a page count that says another page': (view) => fix(view.pager?.count, (count) => (count.text = `9${count.text}`)),
}

describe('a view that drops, repeats or recolours a leaf is caught', () => {
  it.each(Object.keys(TAMPERS))('%s', (key) => {
    const h = host()
    let applied = 0
    for (const page of spread(all.pages)) {
      const data = structuredClone(page.data)
      if (!TAMPERS[key](data.view)) continue
      data.sig = `${page.data.sig} ${key}`
      // 고친 view를 제대로 그렸다면 이 자리에서 처음으로 Python의 기대와 달라진다
      const at = differsAt(told(data.view), page.data.view.expect)
      expect(at, `${key} on ${page.name} changes nothing the facts can see`).toBeGreaterThanOrEqual(0)
      face(h.args(data))
      expect(h.stage(), `${key} on ${page.name} was drawn by React`).toBeNull()
      // 보이는 것은 Python이 그린 BUILD 01의 무대 그대로다. 창에 맞추느라 붙인 것(transform)만 다르다
      const made = build01(page.data.stage)
      made.style.transform = h.old()!.style.transform
      expect(h.old()!.outerHTML).toBe(made.outerHTML)
      expect(h.drawn.at(-1)).toEqual({ v: 1, sig: data.sig, by: 'build01', why: [`content:${at}`], font: 'unseen' })
      applied += 1
      if (applied === 8) break
    }
    expect(applied, `no fixture page where ${key} applies`).toBeGreaterThan(0)
  })

  it('after a wrong view, the next right one is drawn by React again in the same place', () => {
    const h = host()
    const [first, second] = all.pages
    face(h.args(first.data))
    const stage = h.stage()
    const wrong = structuredClone(second.data)
    TAMPERS['a recoloured text'](wrong.view)
    face(h.args({ ...wrong, sig: 'wrong' }))
    expect(h.stage()).toBeNull()
    face(h.args(second.data))
    expect(h.old()).toBeNull()
    expect(differsAt(facts(h.stage()!), second.data.view.expect)).toBe(-1)
    expect(h.drawn.map((drawn) => drawn.by)).toEqual(['react', 'build01', 'react'])
    expect(h.wrap.dataset.mounts).toBe('1')
    expect(stage).not.toBeNull()
  })
})

describe('what the facts cannot see', () => {
  it('blanks inside money pass the check, and are still drawn exactly as written', () => {
    // 목록(facts)은 빈칸을 뺀 글을 적는다. 그래서 빈칸만 다른 글은 검사를 지나간다. 그래도 그려지는 글은 view의 글자 그대로여야 한다
    const page = all.pages.find((each) => money(each.data.view).length > 0)!
    const data = structuredClone(page.data)
    const node = money(data.view)[0]
    const odd = ` ${node.text.slice(0, 2)} ${node.text.slice(2)}\u00a0 `
    node.text = odd
    data.sig = 'odd blanks'
    expect(differsAt(told(data.view), page.data.view.expect)).toBe(-1)
    const h = host()
    face(h.args(data))
    expect(h.drawn.at(-1)!.by).toBe('react')
    const at = texts(data.view).indexOf(node)
    const el = h.stage()!.querySelectorAll('[data-k="text"]')[at]
    expect(el.textContent).toBe(odd)
    expect(el.childNodes.length).toBe(1)
  })
})

describe('facts() and firstDifference()', () => {
  const draw = (html: string): Element => {
    const root = document.createElement('div')
    root.innerHTML = html
    return root
  }

  it('reads a hand-written stage: kinds, typed values, and which button holds each leaf', () => {
    const root = draw(`
      <span class="bx" data-k="box" data-cls="strip" data-where="건네는 말">
        <svg class="ic" data-k="icon" data-icon="eyes-idle" data-fg="onface" data-icon-cls="eyes"></svg>
        <span class="tx" data-k="text" data-fg="onface" data-px="92" data-align="left" data-where="건네는 말">어서\n 오세요</span>
      </span>
      <span data-ghost=""><span class="tx">이전</span></span>
      <button class="bx" data-k="button" data-cls="row" data-pointed="" data-act="open:M010" data-key="M010" aria-label="김치찌개, 9,000원" data-where="menu_card M010">
        <span class="bx" data-k="box" data-cls="" data-key="inner" data-label="속 상자">
          <span class="tx" data-k="text" data-fg="price" data-px="92" data-bold="" data-align="right" data-lock="price" data-amount='["price","M010",9000]' data-where="가격">9,000원</span>
          <svg class="ic" data-k="icon" data-icon="pepper" data-fg="price" data-label="매움"></svg>
        </span>
        <svg class="ic ptr" data-k="icon" data-icon="point" data-fg="ink" data-pointer="gutter"></svg>
      </button>
      <span class="tx" data-k="text" data-fg="ink" data-px="56" data-align="center" data-amount='["line",3,14500]'>14,500원</span>
      <footer data-k="box" data-cls="bar">
        <button class="bx" data-k="button" data-cls="btn" data-act="home" data-key="home" aria-label="처음으로" data-lock="home"><span class="tx" data-k="text" data-fg="ink" data-px="92" data-align="left">처음으로</span></button>
      </footer>`)
    expect(facts(root)).toStrictEqual([
      ['box', 'strip', '', '', '', '', '건네는 말', false],
      ['icon', 'eyes-idle', 'onface', '', 'eyes', -1],
      ['text', '어서오세요', '건네는 말', '', null, 'onface', 92, false, 'left', -1],
      ['button', 'row', 'open:M010', 'M010', '김치찌개, 9,000원', '', 'menu_card M010', true],
      ['box', '', '', 'inner', '속 상자', '', '', false],
      ['text', '9,000원', '가격', 'price', ['price', 'M010', 9000], 'price', 92, true, 'right', 3], // 버튼이 아닌 상자는 건너뛰고 버튼을 가리킨다
      ['icon', 'pepper', 'price', '매움', '', 3],
      ['icon', 'point', 'ink', '', '', -1], // 화살표는 버튼 안에 그려져도 어느 버튼에도 들지 않는다
      ['text', '14,500원', '', '', ['line', 3, 14500], 'ink', 56, false, 'center', -1],
      ['box', 'bar', '', '', '', '', '', false],
      ['button', 'btn', 'home', 'home', '처음으로', 'home', '', false],
      ['text', '처음으로', '', '', null, 'ink', 92, false, 'left', 10],
    ])
  })

  it('stops at a kind it does not know', () => {
    expect(() => facts(draw('<span data-k="video"></span>'))).toThrow()
  })

  it('firstDifference gives the first place two lists part, and -1 when they are the same', () => {
    const a: Fact[] = [['box', 'bar', '', '', '', '', '', false], ['text', '9,000원', '', 'price', ['price', 'M010', 9000], 'price', 92, true, 'left', -1]]
    const copy = structuredClone(a)
    expect(firstDifference(a, copy)).toBe(-1)
    expect(firstDifference([], [])).toBe(-1)
    expect(firstDifference(a, a.slice(0, 1))).toBe(1) // 한쪽이 짧으면 짧은 쪽이 끝난 자리
    expect(firstDifference(a.slice(0, 1), a)).toBe(1)
    expect(firstDifference(a, [])).toBe(0)
    const change = (index: number, value: unknown): Fact[] => {
      const other = structuredClone(a)
      ;(other[1] as unknown[])[index] = value
      return other
    }
    expect(firstDifference(a, change(4, ['price', 'M010', 9001]))).toBe(1)
    expect(firstDifference(a, change(4, ['price', 'M010', '9000']))).toBe(1) // 숫자와 글자는 다르다
    expect(firstDifference(a, change(4, null))).toBe(1)
    expect(firstDifference(a, change(6, '92'))).toBe(1)
    expect(firstDifference(a, change(7, 'true'))).toBe(1)
    expect(firstDifference(a, change(9, 0))).toBe(1)
    expect(firstDifference(change(1, '9,000 원'), a)).toBe(1)
  })
})
