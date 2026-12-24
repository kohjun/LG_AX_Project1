// Python과 맺은 약속. Python이 적어 둔 화면들(fixtures)이 types.ts에 적힌 모양 그대로인지 본다.
// Python이 칸을 더하거나 빼거나 뜻을 바꾸면 여기서 먼저 걸린다. 그때는 types.ts와 그리는 쪽을 함께 고친다.
//
// 다른 시험들이 기대고 있는 것(가리키는 화살표 두 가지, 차례가 뒤섞인 부품, 이름과 다른 그림을 그리는 화면...)이
// 묶음에 정말 들어 있는지도 여기서 본다. 묶음에서 빠지면 그 시험들은 아무것도 보지 않고 지나가게 된다.

import { readdirSync } from 'node:fs'
import { dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'
import { FIELDS, FIELDS_MATCH, VERSION } from './types.ts'
import { fixtures, inside, only, pieces, roots, source, within } from './testing.ts'
import type { Piece, View } from './types.ts'

const all = fixtures()
type Kind = keyof typeof FIELDS

// core/view.py의 TOP. view의 맨 바깥 칸
const TOP = ['v', 'screen', 'lang', 'scale', 'stage', 'page', 'pages', 'center', 'say', 'area', 'pager', 'bar', 'need', 'locked', 'said',
  'short', 'expect', 'probe']

const text = (value: unknown): boolean => typeof value === 'string'
const flag = (value: unknown): boolean => typeof value === 'boolean'
const count = (value: unknown): boolean => Number.isInteger(value) && (value as number) >= 0
const size = (value: unknown): boolean => Number.isInteger(value) && (value as number) > 0
const piece = (value: unknown): boolean => typeof value === 'object' && value !== null && (value as Piece).k in FIELDS
const several = (value: unknown): boolean => Array.isArray(value) && value.length > 0 && value.every(piece)
const oneOf = (...names: string[]) => (value: unknown): boolean => names.includes(value as string)

// 금액의 종류와, 그 금액이 무엇의 것인지 적는 칸의 형식. 주문 줄, 나눠 낸 몫, 낸 돈은 번호로, 나머지는 글자로 가리킨다
const AMOUNT_WHAT: Record<string, 'string' | 'number'> = { price: 'string', extra: 'string', total: 'string', line: 'number', share: 'number', payment: 'number' }

function amount(value: unknown): boolean {
  if (value === null) return true
  if (!Array.isArray(value) || value.length !== 3) return false
  const [kind, what, worth] = value as unknown[]
  return typeof kind === 'string' && typeof what === AMOUNT_WHAT[kind] && Number.isInteger(worth)
}

function pointer(value: unknown): boolean {
  if (value === null) return true
  const held = value as Record<string, unknown>
  return Object.keys(held).sort().join() === 'at,dx,h,w' && (held.at === 'gutter' || held.at === 'edge')
    && Number.isInteger(held.dx) && size(held.w) && size(held.h)
}

// 칸마다 무엇이 들어야 하는가. FIELDS와 같은 칸을 가져야 한다(아래에서 본다)
const HOLDS: { [K in Kind]: Record<(typeof FIELDS)[K][number], (value: unknown) => boolean> } = {
  text: {
    text, px: size, line: size, bold: flag, fg: text, align: oneOf('left', 'center', 'right'), nowrap: flag, where: text, lock: text,
    amount, owned: flag,
  },
  icon: { name: text, use: text, w: size, h: size, fg: text, label: text, cls: text, owned: flag },
  box: {
    button: flag, cls: text, pad: (value) => Array.isArray(value) && value.length === 2 && value.every(count), stretch: flag, center: flag,
    top: flag, minW: count, minH: count, act: text, key: text, label: text, where: text, lock: text, pointed: flag, pointer, child: piece,
  },
  row: { gap: count, wrap: flag, lineGap: count, children: several },
  col: { gap: count, center: flag, children: several },
  cols: { gap: count, children: several },
  split: { gap: count, middle: flag, stack: flag, lineGap: count, left: piece, right: piece },
  lead: { gap: count, first: piece, rest: piece },
}

const sorted = (list: readonly string[]): string[] => [...list].sort()

describe('the shape of what Python sends', () => {
  it('fixtures are version 1 and use only the known kinds and fields', () => {
    expect(VERSION).toBe(1)
    expect(all.v).toBe(VERSION)
    // Python의 FIELDS와 같다. 종류도, 칸의 이름도, 칸의 차례도
    expect(all.fields).toEqual(FIELDS)
    expect(sorted(Object.keys(all.fields))).toEqual(sorted(Object.keys(FIELDS)))
    expect(Object.values(FIELDS_MATCH).every((same) => same === true)).toBe(true)

    const wrong: string[] = []
    const kinds = new Set<string>()
    let seen = 0
    for (const page of all.pages) {
      if (page.data.view.v !== VERSION) wrong.push(`${page.name}: version ${page.data.view.v}`)
      for (const node of pieces(page.data.view)) {
        seen += 1
        kinds.add(node.k)
        const fields = FIELDS[node.k] as readonly string[] | undefined
        if (!fields) wrong.push(`${page.name}: a piece of kind ${node.k}`)
        else if (Object.keys(node).sort().join() !== sorted(['k', ...fields]).join()) wrong.push(`${page.name}: ${node.k} has ${Object.keys(node).join()}`)
      }
    }
    expect(wrong.slice(0, 10)).toEqual([])
    expect(sorted([...kinds])).toEqual(sorted(Object.keys(FIELDS))) // 여덟 가지가 모두 쓰인다
    expect(seen).toBeGreaterThan(10000)
  })

  it('every field holds what types.ts says it holds', () => {
    for (const kind of Object.keys(FIELDS) as Kind[]) expect(sorted(Object.keys(HOLDS[kind]))).toEqual(sorted(FIELDS[kind]))
    const wrong = new Set<string>()
    for (const page of all.pages) {
      for (const node of pieces(page.data.view)) {
        const holds = HOLDS[node.k] as Record<string, (value: unknown) => boolean>
        for (const [field, fits] of Object.entries(holds)) {
          const value = (node as unknown as Record<string, unknown>)[field]
          if (!fits(value)) wrong.add(`${node.k}.${field} = ${JSON.stringify(value)?.slice(0, 60)} (${page.name})`)
        }
      }
    }
    expect([...wrong].slice(0, 10)).toEqual([])
  })

  it('a view has exactly the documented top-level fields, and a message exactly view, icons, stage and sig', () => {
    const wrong: string[] = []
    const holds: Record<string, (view: View) => boolean> = {
      screen: (view) => text(view.screen) && view.screen !== '',
      lang: (view) => view.lang === 'ko' || view.lang === 'en',
      scale: (view) => typeof view.scale === 'number' && view.scale >= 1,
      stage: (view) => view.stage.w === 1920 && view.stage.h === 1080 && Object.keys(view.stage).length === 2,
      page: (view) => count(view.page) && view.page < view.pages,
      pages: (view) => size(view.pages),
      center: (view) => flag(view.center),
      say: (view) => view.say === null || (view.say.k === 'box' && !view.say.button),
      area: (view) => Array.isArray(view.area) && view.area.every((run) => Object.keys(run).sort().join() === 'blocks,name,part'
        && count(run.part) && all.parts.includes(run.name) && Array.isArray(run.blocks) && run.blocks.length > 0 && run.blocks.every(piece)),
      pager: (view) => view.pager === null || (Object.keys(view.pager).sort().join() === 'count,next,prev,reserve'
        && view.pager.count.k === 'text' && view.pager.reserve.length === 3 && view.pager.reserve.every((word) => text(word) && word !== '')
        && [view.pager.prev, view.pager.next].every((arrow) => arrow === null || (arrow.k === 'box' && arrow.button))),
      bar: (view) => Object.keys(view.bar).sort().join() === 'buttons,total' && view.bar.buttons.k === 'row'
        && (view.bar.total === null || view.bar.total.k === 'box'), // 합계는 누를 곳일 때도 있다(장바구니로 가는 버튼)
      need: (view) => Array.isArray(view.need) && view.need.every(text),
      locked: (view) => Array.isArray(view.locked) && view.locked.every(text),
      said: (view) => Array.isArray(view.said) && view.said.every((one) => Array.isArray(one) && one.length === 3 && text(one[0]) && text(one[1]) && Number.isInteger(one[2])),
      short: (view) => Array.isArray(view.short) && view.short.every(text),
      expect: (view) => Array.isArray(view.expect) && view.expect.length > 0,
      probe: (view) => Array.isArray(view.probe) && view.probe.length === 2 && view.probe.every((probe) => Object.keys(probe).sort().join() === 'bold,px,text,w'
        && text(probe.text) && probe.text !== '' && size(probe.px) && flag(probe.bold) && typeof probe.w === 'number' && probe.w > 0),
    }
    expect(sorted(['v', ...Object.keys(holds)])).toEqual(sorted(TOP))
    for (const page of all.pages) {
      if (Object.keys(page).sort().join() !== 'data,name') wrong.push(`${page.name}: a page with ${Object.keys(page).join()}`)
      if (Object.keys(page.data).sort().join() !== 'icons,sig,stage,view') wrong.push(`${page.name}: a message with ${Object.keys(page.data).join()}`)
      if (Object.keys(page.data.view).sort().join() !== sorted(TOP).join()) wrong.push(`${page.name}: a view with ${Object.keys(page.data.view).join()}`)
      if (!text(page.data.sig) || page.data.sig === '') wrong.push(`${page.name}: sig`)
      if (!text(page.data.stage) || !page.data.stage.startsWith('<main id="stage"')) wrong.push(`${page.name}: stage`)
      for (const [field, fits] of Object.entries(holds)) if (!fits(page.data.view)) wrong.push(`${page.name}: ${field}`)
    }
    expect(wrong.slice(0, 10)).toEqual([])
    expect(new Set(all.pages.map((page) => page.name)).size).toBe(all.pages.length)
  })

  it('there is not one coordinate in a view', () => {
    // 자리(x, y)는 브라우저가 정한다. 크기(w, h)는 그림, 무대, 화살표, 글꼴을 재 볼 글에만 있다
    const wrong: string[] = []
    const walk = (value: unknown, path: string, name: string): void => {
      if (Array.isArray(value)) value.forEach((inner, i) => walk(inner, `${path}[${i}]`, name))
      else if (typeof value === 'object' && value !== null) {
        const held = value as Record<string, unknown>
        if ('x' in held || 'y' in held) wrong.push(`${name}: ${path} has a place`)
        const sized = 'w' in held || 'h' in held
        if (sized && !(held.k === 'icon' || /(^|\.)stage$|\.pointer$|^probe\[\d\]$/.test(path))) wrong.push(`${name}: ${path} has a size`)
        for (const [key, inner] of Object.entries(held)) if (key !== 'expect') walk(inner, path ? `${path}.${key}` : key, name)
      }
    }
    for (const page of all.pages) walk(page.data.view, '', page.name)
    expect(wrong.slice(0, 10)).toEqual([])
  })
})

describe('what the pieces promise each other', () => {
  it('a box is a button exactly when it has an act; every button has a label; no button is inside a button', () => {
    const wrong: string[] = []
    let buttons = 0
    for (const page of all.pages) {
      for (const box of only(page.data.view, 'box')) {
        if (box.button !== (box.act !== '')) wrong.push(`${page.name}: ${box.where} button ${box.button} with act "${box.act}"`)
        if (!box.button) continue
        buttons += 1
        if (box.label === '') wrong.push(`${page.name}: a button without a label (${box.act})`)
        if ([...within(box.child)].some((inner) => inner.k === 'box' && inner.button)) wrong.push(`${page.name}: a button inside ${box.act}`)
      }
    }
    expect(wrong.slice(0, 10)).toEqual([])
    expect(buttons).toBeGreaterThan(2500)
  })

  it('owned is true exactly for what sits inside a button', () => {
    const wrong: string[] = []
    const walk = (node: Piece, held: boolean, name: string): void => {
      if ((node.k === 'text' || node.k === 'icon') && node.owned !== held) wrong.push(`${name}: ${node.k} owned ${node.owned}, inside a button ${held}`)
      for (const inner of inside(node)) walk(inner, held || (node.k === 'box' && node.button), name)
    }
    for (const page of all.pages) for (const root of roots(page.data.view)) walk(root.node, false, page.name)
    expect(wrong.slice(0, 10)).toEqual([])
  })

  it('a box is pointed exactly when it has a pointer, and the two kinds of pointer are the two the frame draws', () => {
    const wrong: string[] = []
    const kinds = new Set<string>()
    for (const page of all.pages) {
      for (const box of only(page.data.view, 'box')) {
        if (box.pointed !== (box.pointer !== null)) wrong.push(`${page.name}: ${box.where}`)
        if (box.pointer) kinds.add(JSON.stringify(box.pointer, ['at', 'dx', 'w', 'h']))
      }
    }
    expect(wrong).toEqual([])
    expect([...kinds].sort()).toEqual(['{"at":"edge","dx":-15,"w":30,"h":42}', '{"at":"gutter","dx":-42,"w":34,"h":48}'])
  })

  it('the pager is there exactly when there is more than one page; a single page may be centred, a paged one never', () => {
    const wrong: string[] = []
    for (const page of all.pages) {
      const view = page.data.view
      if ((view.pager !== null) !== (view.pages > 1)) wrong.push(`${page.name}: pager`)
      if (view.center !== (view.pages === 1)) wrong.push(`${page.name}: center`)
      if (!view.pager) continue
      if ((view.pager.prev === null) !== (view.page === 0)) wrong.push(`${page.name}: prev`)
      if ((view.pager.next === null) !== (view.page === view.pages - 1)) wrong.push(`${page.name}: next`)
      // 넘기는 일도 Python이 적어 준 글자 그대로다
      if (view.pager.prev && view.pager.prev.act !== `page:${view.page - 1}`) wrong.push(`${page.name}: prev act ${view.pager.prev.act}`)
      if (view.pager.next && view.pager.next.act !== `page:${view.page + 1}`) wrong.push(`${page.name}: next act ${view.pager.next.act}`)
      if (view.pager.count.text !== `${view.page + 1}/${view.pages}`) wrong.push(`${page.name}: count ${view.pager.count.text}`)
    }
    expect(wrong.slice(0, 10)).toEqual([])
  })

  it('the locks named on the pieces are the locks the view lists', () => {
    const wrong: string[] = []
    for (const page of all.pages) {
      const view = page.data.view
      const named = new Set([...only(view, 'box'), ...only(view, 'text')].map((node) => node.lock).filter((lock) => lock !== ''))
      if (sorted([...named]).join() !== sorted(view.locked).join()) wrong.push(`${page.name}: ${[...named].join()} against ${view.locked.join()}`)
    }
    expect(wrong.slice(0, 10)).toEqual([])
  })

  it('every picture a page draws is in the table sent with it, and the table is the same on every page', () => {
    const wrong: string[] = []
    const table = JSON.stringify(all.icons)
    for (const page of all.pages) {
      if (JSON.stringify(page.data.icons) !== table) wrong.push(`${page.name}: another table`)
      for (const icon of only(page.data.view, 'icon')) if (!(icon.use in page.data.icons)) wrong.push(`${page.name}: ${icon.use}`)
    }
    expect(wrong.slice(0, 10)).toEqual([])
    expect(Object.keys(all.icons)).toContain('point') // 가리키는 화살표. view의 조각으로는 오지 않고 틀이 그린다
    for (const [name, drawn] of Object.entries(all.icons)) {
      expect(drawn.length, name).toBe(2)
      expect(drawn[0], name).toMatch(/^\d+ \d+ \d+ \d+$/)
      expect(drawn[1], name).toMatch(/^</)
    }
  })

  it('the expected facts have the shape facts() gives: 8, 10 and 6 fields, and an owner that is an earlier button', () => {
    const wrong: string[] = []
    let facts = 0
    for (const page of all.pages) {
      page.data.view.expect.forEach((fact, i) => {
        facts += 1
        const types = fact.map((value) => (value === null ? 'null' : Array.isArray(value) ? 'list' : typeof value)).join()
        const fits = fact[0] === 'box' || fact[0] === 'button' ? types === 'string,string,string,string,string,string,string,boolean'
          : fact[0] === 'text' ? /^string,string,string,string,(null|list),string,number,boolean,string,number$/.test(types)
            : fact[0] === 'icon' ? types === 'string,string,string,string,string,number' : false
        if (!fits) wrong.push(`${page.name}: fact ${i} is ${types}`)
        if (fact[0] === 'text' && !amount(fact[4])) wrong.push(`${page.name}: fact ${i} has a broken amount`)
        if (fact[0] === 'text' || fact[0] === 'icon') {
          const owner = fact.at(-1) as number
          if (owner !== -1 && !(owner >= 0 && owner < i && page.data.view.expect[owner][0] === 'button')) wrong.push(`${page.name}: fact ${i} is owned by ${owner}`)
        }
      })
    }
    expect(wrong.slice(0, 10)).toEqual([])
    expect(facts).toBeGreaterThan(11000)
  })
})

describe('what the other tests lean on is really in the fixtures', () => {
  const views = all.pages.map((page) => page.data.view)

  it('there are hundreds of pages, in both languages, at every scale, for every screen', () => {
    expect(all.pages.length).toBeGreaterThan(400)
    expect(sorted([...new Set(views.map((view) => view.lang))])).toEqual(['en', 'ko'])
    expect(new Set(views.map((view) => view.scale)).size).toBeGreaterThan(2)
    expect(new Set(views.map((view) => view.screen)).size).toBeGreaterThan(6)
    expect(views.filter((view) => view.pager).length).toBeGreaterThan(100)
    expect(views.filter((view) => view.say === null).length).toBeGreaterThan(0)
    expect(views.filter((view) => view.bar.total === null).length).toBeGreaterThan(0)
    expect(views.filter((view) => view.said.length > 0).length).toBeGreaterThan(20)
    expect(views.filter((view) => view.short.length > 0).length).toBeGreaterThan(20)
  })

  it('every kind of amount, every lock and every part is drawn somewhere', () => {
    const kinds = new Set(views.flatMap((view) => only(view, 'text')).map((node) => node.amount?.[0]).filter(Boolean))
    expect(sorted([...kinds] as string[])).toEqual(sorted(Object.keys(AMOUNT_WHAT)))
    expect(new Set(views.flatMap((view) => view.locked)).size).toBeGreaterThan(7)
    expect(sorted([...new Set(views.flatMap((view) => view.area.map((run) => run.name)))])).toEqual(sorted(all.parts.filter((name) => name !== 'pager')))
  })

  it('both kinds of pointer, a pointed bar button and a pointed pager arrow are there', () => {
    const pointed = views.flatMap((view) => only(view, 'box').filter((box) => box.pointer).map((box) => box.pointer!.at))
    expect(pointed.filter((at) => at === 'gutter').length).toBeGreaterThan(5)
    expect(pointed.filter((at) => at === 'edge').length).toBeGreaterThan(5)
    expect(views.some((view) => [...within(view.bar.buttons)].some((node) => node.k === 'box' && node.pointer))).toBe(true)
  })

  it('a picture drawn under another name, parts out of order, and a text that wraps are there', () => {
    expect(views.some((view) => only(view, 'icon').some((icon) => icon.name !== icon.use))).toBe(true)
    expect(views.filter((view) => view.area.some((run, n) => n > 0 && run.part < view.area[n - 1].part)).length).toBeGreaterThan(5)
    expect(views.some((view) => only(view, 'text').some((node) => !node.nowrap && node.text.includes(' ')))).toBe(true)
    expect(views.some((view) => only(view, 'row').some((row) => row.wrap))).toBe(true)
    expect(views.some((view) => only(view, 'split').some((split) => split.stack))).toBe(true)
  })

  it('no text holds a newline or doubled blanks today, which is why text.test.tsx draws its own', () => {
    // 이것이 바뀌면(설계서가 줄바꿈을 받게 되면) 모든 쪽을 보는 시험들이 그 글도 함께 보게 된다. 그때 이 시험을 고친다
    const odd = views.flatMap((view) => only(view, 'text')).filter((node) => /\n|  |^ | $|[\t\u00a0\u3000]/.test(node.text))
    expect(odd.map((node) => node.text)).toEqual([])
  })
})

describe('what goes into the bundle', () => {
  const here = dirname(fileURLToPath(import.meta.url)) // src
  const files = (readdirSync(here, { recursive: true }) as string[]).map((name) => name.replaceAll('\\', '/'))
  const sources = files.filter((name) => /\.(ts|tsx|css)$/.test(name) && !/\.test\.tsx?$/.test(name) && name !== 'testing.ts')

  it('no source that is bundled reaches for the fixtures, the test helpers or Node', () => {
    expect(sources.length).toBeGreaterThan(30)
    expect(sources).toContain('streamlit.tsx')
    for (const name of sources) {
      const written = source(name)
      expect(written.includes('testing'), name).toBe(false)
      expect(written.includes('fixtures'), name).toBe(false)
      expect(/from 'node:|require\(/.test(written), name).toBe(false)
    }
  })

  it('every test file sits directly under src, where the build looks for it', () => {
    const tests = files.filter((name) => /\.test\.tsx?$/.test(name))
    expect(tests.every((name) => !name.includes('/'))).toBe(true)
    expect(tests.length).toBeGreaterThan(5)
  })
})
