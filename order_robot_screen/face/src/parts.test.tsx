// 부품(R7). 설계서의 부품마다 그것을 그리는 것이 하나씩 있고, 그 부품의 줄은 그것을 거쳐서만 화면에 나온다.
// 건네는 말, 쪽 넘기기, 잠긴 줄, 가리키는 화살표는 부품이 아니라 틀의 것이다.
//
// 어느 줄이 어느 부품의 것인지(묶음의 part와 name)는 브라우저의 검사(facts)가 보지 못한다. 그래서 여기서 본다.

import type { ReactNode } from 'react'
import { flushSync } from 'react-dom'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { Pager } from './frame/Pager.tsx'
import { IconTable } from './layout/Icon.tsx'
import { PARTS, RUNS } from './parts/index.ts'
import face from './streamlit.tsx'
import { fixtures, host, squeezed, Watcher, within } from './testing.ts'
import type { Data, Piece, View } from './types.ts'

const all = fixtures()

beforeAll(() => {
  vi.stubGlobal('ResizeObserver', Watcher)
})

/** 줄 하나가 목록(facts)에 몇 줄을 적는가. 글, 그림, 상자, 그리고 가리키는 화살표 */
function factsIn(block: Piece): number {
  return [...within(block)].filter((node) => node.k === 'text' || node.k === 'icon' || node.k === 'box').length
    + [...within(block)].filter((node) => node.k === 'box' && node.pointer).length
}

const wordsOf = (blocks: Piece[]): string => squeezed(blocks.flatMap((block) => [...within(block)]).map((node) => (node.k === 'text' ? node.text : '')).join(''))
const sections = (stage: Element): Element[] => [...stage.querySelectorAll('section')]

describe('the registry', () => {
  it("the registry has exactly the spec's part names", () => {
    // 이름은 Python의 core.spec.PARTS에서 온 것이다(fixtures에 함께 적혀 있다)
    expect(all.parts.length).toBeGreaterThan(10)
    expect(Object.keys(PARTS).sort()).toEqual([...all.parts].sort())
    expect(Object.keys(RUNS).sort()).toEqual(all.parts.filter((name) => name !== 'pager').sort())
    for (const made of Object.values(PARTS)) expect(typeof made).toBe('function')
    expect(new Set(Object.values(PARTS)).size).toBe(all.parts.length) // 부품마다 제 것이 따로 있다
  })

  it('the part named pager is the pager of the frame, and no run may use it', () => {
    expect(PARTS.pager).toBe(Pager)
    expect('pager' in RUNS).toBe(false)
    for (const page of all.pages) for (const run of page.data.view.area) expect(run.name).not.toBe('pager')
  })

  it('every part that places blocks is reached by some fixture page', () => {
    const used = new Set(all.pages.flatMap((page) => page.data.view.area.map((run) => run.name)))
    expect([...used].sort()).toEqual(Object.keys(RUNS).sort())
  })
})

describe('a part component', () => {
  let mounted: { unmount: () => void } | null = null
  afterEach(() => {
    mounted?.unmount()
    mounted = null
    document.body.innerHTML = ''
  })

  const draw = (node: ReactNode): HTMLElement => {
    const box = document.createElement('div')
    document.body.appendChild(box)
    const root = createRoot(box)
    mounted = root
    flushSync(() => root.render(node))
    return box
  }

  it.each(Object.keys(RUNS))('%s draws one section with its name, the index it was given, and its blocks in order', (name) => {
    const page = all.pages.find((each) => each.data.view.area.some((run) => run.name === name && run.blocks.length > 0))!
    const blocks = page.data.view.area.find((run) => run.name === name)!.blocks
    const Made = RUNS[name as keyof typeof RUNS]
    const box = draw(<IconTable value={page.data.icons}><Made index={7} blocks={blocks} /></IconTable>)
    expect(box.children.length).toBe(1)
    const section = box.children[0]
    expect(section.tagName).toBe('SECTION')
    expect([...section.classList].sort()).toEqual(['part', name].sort())
    expect(section.getAttributeNames().sort()).toEqual(['class', 'data-part', 'data-part-index'])
    expect(section.getAttribute('data-part')).toBe(name)
    expect(section.getAttribute('data-part-index')).toBe('7')
    // 받은 줄을 하나씩, 받은 차례대로. 더 그리지도 덜 그리지도 않는다
    expect(section.children.length).toBe(blocks.length)
    blocks.forEach((block, i) => {
      expect(section.children[i].querySelectorAll('[data-k]').length + (section.children[i].hasAttribute('data-k') ? 1 : 0)).toBe(factsIn(block))
      expect(squeezed(section.children[i].textContent ?? '')).toBe(wordsOf([block]))
    })
    expect([...section.childNodes].every((child) => child.nodeType === 1)).toBe(true)
  })

  it('a part given only some of its blocks, and not the first, draws just those', () => {
    // 한 부품의 줄이 떨어져 놓이면 여러 번에 나눠 받는다. 제 줄을 다 받았다고 여기면 안 된다
    const page = all.pages.find((each) => each.data.view.area.some((run) => run.blocks.length > 2))!
    const run = page.data.view.area.find((each) => each.blocks.length > 2)!
    const Made = RUNS[run.name as keyof typeof RUNS]
    const rest = run.blocks.slice(1)
    const section = draw(<IconTable value={page.data.icons}><Made index={0} blocks={rest} /></IconTable>).children[0]
    expect(section.children.length).toBe(rest.length)
    expect(squeezed(section.textContent ?? '')).toBe(wordsOf(rest))
    const none = draw(<IconTable value={page.data.icons}><Made index={0} blocks={[]} /></IconTable>).children[0]
    expect(none.childNodes.length).toBe(0)
  })
})

describe('runs on the stage', () => {
  // 모든 쪽을 한 번씩 그려서 본다. 아래 두 시험이 그때 본 것을 따진다
  const wrong = { runs: [] as string[], frame: [] as string[] }
  const seen = { pages: 0, orders: 0 }

  beforeAll(() => {
    const h = host()
    for (const page of all.pages) {
      const { view } = page.data
      face(h.args(page.data))
      seen.pages += 1
      const stage = h.stage()!
      const drawn = sections(stage)
      const bad = (what: string): number => wrong.runs.push(`${page.name}: ${what}`)
      if (drawn.length !== view.area.length) bad(`${view.area.length} runs drawn as ${drawn.length} sections`)
      view.area.forEach((run, n) => {
        const section = drawn[n]
        if (!section) return
        if (!section.parentElement?.hasAttribute('data-track') || section.parentElement.parentElement?.getAttribute('data-zone') !== 'area') bad(`run ${n} is not in the area`)
        if ([...section.classList].sort().join(' ') !== ['part', run.name].sort().join(' ')) bad(`run ${n} has class ${section.className}`)
        if (section.getAttribute('data-part') !== run.name) bad(`run ${n} is named ${section.getAttribute('data-part')}`)
        if (section.getAttribute('data-part-index') !== String(run.part)) bad(`run ${n} is numbered ${section.getAttribute('data-part-index')}`)
        if (section.getAttributeNames().length !== 3) bad(`run ${n} carries something more`)
        // 그 묶음의 줄만, 모두 들어 있다
        if (section.children.length !== run.blocks.length) bad(`run ${n} holds ${section.children.length} blocks`)
        if (section.querySelectorAll('[data-k]').length !== run.blocks.reduce((sum, block) => sum + factsIn(block), 0)) bad(`run ${n} holds the wrong number of leaves`)
        if (squeezed(section.textContent ?? '') !== wordsOf(run.blocks)) bad(`run ${n} holds other words`)
      })
      // 틀이 놓은 차례 그대로다. 번호가 커지는 차례가 아닐 수 있고, React는 차례를 바꾸지 않는다
      const order = view.area.map((run) => run.part)
      if (order.some((part, n) => n > 0 && part < order[n - 1])) seen.orders += 1
      if (drawn.map((section) => section.getAttribute('data-part-index')).join() !== order.join()) bad('sections are in another order')

      // 부품의 테두리 안에는 틀의 것이 없고, 틀의 것 안에는 부품의 테두리가 없다
      if (stage.querySelector('section [data-zone], section [data-track], section [data-ghost], section nav, section footer, section section')) wrong.frame.push(page.name)
      if (stage.querySelector('[data-zone="say"] section, [data-zone="pager"] section, [data-zone="bar"] section')) wrong.frame.push(page.name)
    }
  })

  it("each run sits in its part's section with name and index", () => {
    expect(wrong.runs.slice(0, 12)).toEqual([])
    expect(seen.pages).toBe(all.pages.length)
    expect(seen.orders).toBeGreaterThan(5) // (0,3,2), (2,1) 같은 차례가 묶음에 들어 있다
  })

  it('no part section holds a zone, a track, reserve words or the bar', () => {
    expect(wrong.frame).toEqual([])
    expect(seen.pages).toBe(all.pages.length)
  })

  it('an order such as (0,2,1) is drawn as it is placed', () => {
    const page = all.pages.find((each) => each.data.view.area.length === 3)!
    const data = structuredClone(page.data)
    ;[0, 2, 1].forEach((part, n) => (data.view.area[n].part = part))
    data.sig = 'order 0 2 1'
    const h = host()
    face(h.args(data))
    expect(h.drawn.at(-1)!.by).toBe('react') // 번호는 목록(facts)에 없다. 검사는 지나간다
    const drawn = sections(h.stage()!)
    expect(drawn.map((section) => section.getAttribute('data-part-index'))).toEqual(['0', '2', '1'])
    expect(drawn.map((section) => section.getAttribute('data-part'))).toEqual(page.data.view.area.map((run) => run.name))
    drawn.forEach((section, n) => expect(squeezed(section.textContent ?? '')).toBe(wordsOf(page.data.view.area[n].blocks)))
  })

  it('one part index in two runs gives two sections, each with its own blocks', () => {
    // 오늘의 화면에서는 생기지 않는 일이다(Python이 한 부품의 이어진 줄을 한 묶음으로 보낸다). 그래서 손으로 만들어 본다.
    // 묶음이 어느 부품의 것인지는 목록(facts)에 없으므로, 기대(expect)는 그대로 두어도 React가 그린다

    // 하나. 세 묶음 가운데 셋째를 첫째와 같은 부품의 것으로 적는다. 같은 부품의 묶음 사이에 다른 부품이 끼어 있다
    const three = all.pages.find((each) => each.data.view.area.length === 3 && each.data.view.area[0].part !== each.data.view.area[1].part)!
    const apart = structuredClone(three.data)
    const [a, b, c] = apart.view.area
    Object.assign(c, { part: a.part, name: a.name })
    apart.sig = 'one part, two runs apart'
    const h = host()
    face(h.args(apart))
    expect(h.drawn.at(-1)).toEqual({ v: 1, sig: apart.sig, by: 'react', why: [], font: 'unseen' })
    let drawn = sections(h.stage()!)
    expect(drawn.map((section) => section.getAttribute('data-part-index'))).toEqual([String(a.part), String(b.part), String(a.part)])
    expect(drawn.map((section) => section.getAttribute('data-part'))).toEqual([a.name, b.name, a.name])
    expect(drawn.map((section) => section.className)).toEqual([`part ${a.name}`, `part ${b.name}`, `part ${a.name}`])
    // 묶음마다 제 줄만 들어 있다. 같은 부품이라고 한데 모으지 않는다
    drawn.forEach((section, n) => {
      expect(section.children.length).toBe(apart.view.area[n].blocks.length)
      expect(squeezed(section.textContent ?? '')).toBe(wordsOf(apart.view.area[n].blocks))
    })

    // 둘. 줄이 여럿인 묶음 하나를 둘로 가른다. 첫 줄을 받지 못한 쪽도 제 줄을 그대로 그린다
    const long = all.pages.find((each) => each.data.view.area.length === 1 && each.data.view.area[0].blocks.length >= 3)!
    const cut = structuredClone(long.data)
    const run = cut.view.area[0]
    cut.view.area = [{ ...run, blocks: run.blocks.slice(0, 1) }, { ...run, blocks: run.blocks.slice(1) }]
    cut.sig = 'one part, two runs side by side'
    face(h.args(cut))
    expect(h.drawn.at(-1)).toEqual({ v: 1, sig: cut.sig, by: 'react', why: [], font: 'unseen' })
    drawn = sections(h.stage()!)
    expect(drawn.map((section) => section.getAttribute('data-part-index'))).toEqual([String(run.part), String(run.part)])
    expect(drawn.map((section) => section.children.length)).toEqual([1, run.blocks.length - 1])
    expect(squeezed(drawn[0].textContent ?? '')).toBe(wordsOf(run.blocks.slice(0, 1)))
    expect(squeezed(drawn[1].textContent ?? '')).toBe(wordsOf(run.blocks.slice(1)))
  })

  it('a run of a part nobody knows, or of the pager, is not drawn by React', () => {
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => {})
    const h = host()
    const page = all.pages.find((each) => each.data.view.area.length > 0)!
    for (const name of ['pager', 'nothing', 'constructor', 'toString']) {
      const data = structuredClone(page.data) as Data
      ;(data.view.area[0] as { name: string }).name = name
      data.sig = `part ${name}`
      face(h.args(data))
      expect(h.stage(), name).toBeNull()
      expect(h.old(), name).not.toBeNull()
      expect(h.drawn.at(-1)!.by).toBe('build01')
      expect(h.drawn.at(-1)!.why[0]).toMatch(/^error:/)
    }
    face(h.args(page.data))
    expect(h.stage()).not.toBeNull()
    expect(h.wrap.dataset.mounts).toBe('1')
    quiet.mockRestore()
  })
})

describe('what belongs to the frame', () => {
  it('say strip, pager, bar and pointer come only from the frame components', async () => {
    // 틀의 네 가지를 표시만 남기는 것으로 바꿔 끼운다. 그러고도 건네는 말, 쪽 넘기기, 잠긴 줄, 화살표가 그려진다면
    // 다른 무엇(부품이나 조각)이 그것을 그리고 있다는 뜻이다
    vi.resetModules()
    const mark = (what: string) => () => <i data-mark={what} />
    vi.doMock('./frame/SayStrip.tsx', () => ({ SayStrip: mark('say') }))
    vi.doMock('./frame/Pager.tsx', () => ({ Pager: mark('pager') }))
    vi.doMock('./frame/LockedBar.tsx', () => ({ LockedBar: mark('bar') }))
    vi.doMock('./frame/Pointer.tsx', () => ({ Pointer: mark('pointer') }))
    const { Stage } = await import('./frame/Stage.tsx')

    const box = document.createElement('div')
    document.body.appendChild(box)
    const root = createRoot(box)
    const count = (what: string): number => box.querySelectorAll(`i[data-mark="${what}"]`).length
    let [pointers, pagers, says] = [0, 0, 0]
    for (const page of all.pages) {
      const view: View = page.data.view
      flushSync(() => root.render(<Stage view={view} icons={page.data.icons} />))
      // 부품의 줄 안에 있는 화살표만 남는다. 잠긴 줄과 쪽 넘기기 안의 화살표는 그것들과 함께 사라졌다
      const arrows = view.area.flatMap((run) => run.blocks).flatMap((block) => [...within(block)]).filter((node) => node.k === 'box' && node.pointer).length
      expect(count('say')).toBe(view.say ? 1 : 0)
      expect(count('pager')).toBe(view.pager ? 1 : 0)
      expect(count('bar')).toBe(1)
      expect(count('pointer')).toBe(arrows)
      expect(box.querySelectorAll('[data-zone="say"], [data-zone="pager"], [data-zone="bar"], nav, footer, [data-ghost], .ptr, [data-pointer], [data-icon="point"]').length).toBe(0)
      // 부품의 줄은 그대로 그려진다
      expect(box.querySelectorAll('section').length).toBe(view.area.length)
      pointers += count('pointer')
      pagers += count('pager')
      says += count('say')
    }
    expect([pointers > 10, pagers > 100, says > 100]).toEqual([true, true, true])
    root.unmount()
    box.remove()
    for (const name of ['SayStrip', 'Pager', 'LockedBar', 'Pointer']) vi.doUnmock(`./frame/${name}.tsx`)
    vi.resetModules()
  })
})
