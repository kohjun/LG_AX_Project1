// Streamlit이 부르는 함수(streamlit.tsx)를 Streamlit이 부르듯이 불러 본다.
//
//     React는 끼워 넣는 곳마다 한 번만 올리고, 그 뒤로는 그 자리에서 고쳐 그린다
//     누른 곳에 적힌 일(act)을 그대로 보낸다. 쪽 넘기기도 그저 그런 일 가운데 하나다
//     누가 그렸는지는 화면마다 한 번 알린다
//     React가 그리지 못하면 BUILD 01의 무대가 나온다. 빈 화면은 없고, 누르는 것도 그대로 된다
//
// jsdom에는 크기가 없다. 넘침과 글꼴을 보는 검사(check.ts)는 크기를 지어내서 그 갈림길만 본다.
// 실제로 넘치는지, 글꼴이 맞는지는 브라우저에서 봐야 한다.

import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { facts } from './facts.ts'
import face from './streamlit.tsx'
import { fixtures, host, only, spread, Watcher, type Host, type Page } from './testing.ts'
import type { Data, Drawn, Fact, View } from './types.ts'

const all = fixtures()
const react = (sig: string, font: Drawn['font'] = 'unseen'): Drawn => ({ v: 1, sig, by: 'react', why: [], font })
const build01 = (sig: string, why: string[], font: Drawn['font'] = 'unseen'): Drawn => ({ v: 1, sig, by: 'build01', why, font })
const press = (el: Element): boolean => el.dispatchEvent(new MouseEvent('click', { bubbles: true }))
const acts = (view: View): string[] => only(view, 'box').filter((node) => node.button).map((node) => node.act)
/** 서로 다른 화면 n개. 묶음에는 내용이 같은 쪽도 들어 있다 */
const distinct = (n: number): Page[] => [...new Map(spread(all.pages).map((page) => [page.data.sig, page])).values()].slice(0, n)
const paged = all.pages.find((page) => page.data.view.pager?.next?.act === 'page:1' && page.data.view.pager.prev === null)!
/** React가 올라갔다가 통째로 멈춘 뒤의 뒷정리는 한 박자 늦게 온다 */
const settled = (): Promise<void> => new Promise((done) => setTimeout(done, 0))

/** 그 쪽을 베껴서 고친 것 */
function changed(page: Page, sig: string, change: (view: View) => void): Data {
  const data = structuredClone(page.data)
  change(data.view)
  return { ...data, sig }
}

/** BUILD 01의 무대가 Python이 보낸 그대로 놓였는가. 창에 맞추느라 붙인 것(transform)만 다르다 */
function expectOld(h: Host, html: string): void {
  const old = h.old()
  expect(old).not.toBeNull()
  expect(h.stage()).toBeNull()
  expect(h.shadow.querySelectorAll('#stage').length).toBe(1)
  const made = document.createElement('div')
  made.innerHTML = html
  ;(made.firstElementChild as HTMLElement).style.transform = old!.style.transform
  expect(old!.outerHTML).toBe(made.innerHTML)
}

/** 속성의 차례를 뺀 모습. 고쳐 그리면 새로 붙는 속성이 뒤에 놓이는데, 그것은 다른 것이 아니다 */
function shape(el: Element): string {
  const value = (name: string): string => (name === 'style'
    ? el.getAttribute(name)!.split(';').map((part) => part.trim()).filter(Boolean).sort().join(';')
    : el.getAttribute(name)!)
  const attrs = el.getAttributeNames().sort().map((name) => `${name}=${JSON.stringify(value(name))}`)
  const inner = [...el.childNodes].map((child) => (child instanceof Element ? shape(child) : JSON.stringify(child.nodeValue)))
  return `<${el.tagName} ${attrs.join(' ')}>${inner.join('')}</${el.tagName}>`
}

beforeEach(() => {
  vi.stubGlobal('ResizeObserver', Watcher)
  Watcher.live.clear()
})

afterEach(() => {
  vi.restoreAllMocks()
  document.body.innerHTML = ''
})

describe('mounting', () => {
  it('mounts once per parent and updates in place', () => {
    const h = host()
    const listen = vi.spyOn(h.wrap, 'addEventListener')
    const pages = distinct(40)
    face(h.args(pages[0].data))
    const ears = listen.mock.calls.length // 우리 것 하나와 React가 제 뿌리에 다는 것들
    const [stage, hold] = [h.stage(), h.wrap.firstElementChild]
    expect(stage).not.toBeNull()
    for (const page of pages.slice(1)) {
      face(h.args(page.data))
      expect(h.stage()).toBe(stage) // 같은 무대를 고쳐 그린다. 새로 만들지 않는다
      expect(h.stage()!.getAttribute('data-screen')).toBe(page.data.view.screen)
    }
    expect(h.wrap.firstElementChild).toBe(hold)
    expect(h.wrap.children.length).toBe(1)
    expect(h.wrap.dataset.mounts).toBe('1')
    expect(h.drawn.map((drawn) => drawn.sig)).toEqual(pages.map((page) => page.data.sig))
    // 첫 화면 뒤로는 듣는 귀를 더 달지 않고, 크기를 지켜보는 것도 하나뿐이다.
    // Streamlit은 화면이 바뀔 때 치우는 함수를 부르지 않으므로, 부를 때마다 달면 쌓인다
    expect(ears).toBeGreaterThan(0)
    expect(listen.mock.calls.length).toBe(ears)
    expect(Watcher.live.size).toBe(1)
    press(h.stage()!.querySelector('button')!)
    expect(h.touched.length).toBe(1) // 마흔 번 불린 뒤에도 한 번 누르면 한 번 보낸다
  })

  it('a page drawn after other pages is the same as that page drawn alone', () => {
    // 앞 화면의 것이 하나라도 남으면(지우지 않은 속성, 남은 조각) 여기서 걸린다. 모든 쪽을 본다
    const h = host()
    const wrong: string[] = []
    for (const page of all.pages) {
      face(h.args(page.data))
      const alone = host()
      const done = face(alone.args(page.data))
      const [fresh, inPlace] = [shape(alone.wrap), shape(h.wrap)]
      if (fresh !== inPlace || fresh.length < 1000) wrong.push(page.name)
      done()
      alone.shadow.host.remove()
    }
    expect(wrong).toEqual([])
    expect(h.wrap.dataset.mounts).toBe('1')
  })

  it('each parent has its own stage, its own count and its own ears', () => {
    const [one, two] = [host(), host()]
    const [a, b] = distinct(2)
    face(one.args(a.data))
    face(two.args(b.data))
    face(one.args(b.data))
    expect([one.wrap.dataset.mounts, two.wrap.dataset.mounts]).toEqual(['1', '1'])
    expect(one.stage()).not.toBe(two.stage())
    press(two.stage()!.querySelector('button')!)
    expect([one.touched.length, two.touched.length]).toEqual([0, 1])
  })

  it('the entry draws and checks before it returns, with no help from the caller', () => {
    const h = host()
    const page = all.pages[3]
    face(h.args(page.data))
    expect(facts(h.stage()!)).toStrictEqual(page.data.view.expect)
    expect(h.drawn).toEqual([react(page.data.sig)])
  })

  it('a parent without a wrapper gets one, with the class the colours hang on', () => {
    const outer = document.createElement('div')
    document.body.appendChild(outer)
    const drawn: unknown[] = []
    face({ data: all.pages[1].data, parentElement: outer, setStateValue: (_, value) => drawn.push(value), setTriggerValue: () => {} })
    const wrap = outer.querySelector(':scope > .wrap')!
    expect(wrap.classList.contains('face2')).toBe(true) // view.css()의 색과 모양은 모두 .face2 아래에 적혀 있다
    expect(wrap.querySelector('main.stage2')).not.toBeNull()
    expect(drawn).toEqual([react(all.pages[1].data.sig)])

    // 감싼 칸이 있는데 face2가 없으면 붙인다
    const bare = document.createElement('div')
    bare.innerHTML = '<div class="wrap"></div>'
    document.body.appendChild(bare)
    face({ data: all.pages[1].data, parentElement: bare, setStateValue: () => {}, setTriggerValue: () => {} })
    expect(bare.children.length).toBe(1)
    expect(bare.children[0].className).toBe('wrap face2')
    expect(bare.querySelector('.wrap > .hold2 > main.stage2')).not.toBeNull()
  })

  it('when the host puts a new wrapper in place, the stage is drawn in it and the old one is let go', () => {
    const h = host()
    const [a, b] = distinct(2)
    face(h.args(a.data))
    const fresh = document.createElement('div')
    fresh.className = 'wrap face2'
    h.wrap.replaceWith(fresh)
    face(h.args(b.data))
    expect(fresh.querySelector('main.stage2')!.getAttribute('data-screen')).toBe(b.data.view.screen)
    expect(fresh.dataset.mounts).toBe('1')
    expect(h.wrap.children.length).toBe(0) // 떼어 낸 칸은 비웠다
    expect(Watcher.live.size).toBe(1)
    press(fresh.querySelector('button')!)
    expect(h.touched.length).toBe(1)
  })

  it('cleanup unmounts and forgets the parent', () => {
    const h = host()
    const [a, b] = distinct(2)
    const unlisten = vi.spyOn(h.wrap, 'removeEventListener')
    const done = face(h.args(a.data))
    expect(Watcher.live.size).toBe(1)
    done()
    expect(h.wrap.children.length).toBe(0)
    expect(Watcher.live.size).toBe(0)
    expect(unlisten.mock.calls.filter((call) => call[0] === 'click').length).toBe(1)
    // 귀를 뗐으므로, 버튼이 남아 있었다 해도 눌러서 가는 것이 없다
    h.wrap.innerHTML = '<button data-act="left behind"></button>'
    press(h.wrap.firstElementChild!)
    expect(h.touched).toEqual([])
    h.wrap.innerHTML = ''
    expect(() => done()).not.toThrow() // 두 번 불러도 괜찮다

    // 잊었으므로 다시 부르면 처음처럼 올린다. 듣는 귀도 다시 하나다
    face(h.args(b.data))
    expect(h.stage()!.getAttribute('data-screen')).toBe(b.data.view.screen)
    expect(h.wrap.dataset.mounts).toBe('2')
    press(h.stage()!.querySelector('button')!)
    expect(h.touched.length).toBe(1)
  })
})

describe('touches', () => {
  it('a press sends the act string and a time, and page:1 is sent like any other act', () => {
    const h = host()
    const { view } = paged.data
    face(h.args(paged.data))
    const stage = h.stage()!
    const before = h.wrap.innerHTML
    const start = Date.now()
    // 버튼마다 그 안의 글이나 그림을 누른다. 눌리는 것은 대개 버튼 자신이 아니라 그 속이다
    for (const button of stage.querySelectorAll('button')) press(button.querySelector('[data-k]') ?? button)
    expect(h.touched.map((touch) => touch.act)).toEqual(acts(view)) // 적힌 글 그대로, 누른 차례대로, 한 번씩
    expect(acts(view).length).toBeGreaterThan(3)
    for (const touch of h.touched) {
      expect(Object.keys(touch).sort()).toEqual(['act', 'at'])
      expect(touch.at).toBeGreaterThanOrEqual(start)
      expect(touch.at).toBeLessThanOrEqual(Date.now())
    }
    expect(h.names).toEqual(['drawn', ...acts(view).map(() => 'touch')])

    h.touched.length = 0
    press(stage.querySelector('button[data-role="next"]')!)
    expect(h.touched).toEqual([{ act: 'page:1', at: expect.any(Number) }])
    // React는 쪽을 스스로 넘기지 않는다. Python이 다음 쪽을 보낼 때까지 화면은 그대로다
    expect(h.wrap.innerHTML).toBe(before)
    expect(stage.getAttribute('data-page')).toBe('0')
    expect(h.drawn.length).toBe(1)
  })

  it('a press outside a button sends nothing', () => {
    const h = host()
    face(h.args(paged.data))
    const stage = h.stage()!
    const outside = [h.wrap, stage, ...stage.querySelectorAll('[data-zone], [data-track], section, [data-k="box"], [data-ghost]')]
    outside.push(...[...stage.querySelectorAll('[data-k="text"], svg')].filter((el) => !el.closest('button')))
    expect(outside.length).toBeGreaterThan(8)
    for (const el of outside) press(el)
    expect(h.touched).toEqual([])
    // click이 아닌 것도 보내지 않는다
    stage.querySelector('button')!.dispatchEvent(new MouseEvent('mousedown', { bubbles: true }))
    stage.querySelector('button')!.dispatchEvent(new KeyboardEvent('keydown', { key: 'a', bubbles: true }))
    expect(h.touched).toEqual([])
  })

  it('one press is one touch however many screens came before, and it goes to the newest caller', () => {
    const h = host()
    const pages = distinct(25)
    for (const page of pages) face(h.args(page.data))
    const newest: unknown[] = []
    const last = pages.at(-1)!
    face({ ...h.args(last.data), setTriggerValue: (name, value) => newest.push([name, value]) })
    press(h.stage()!.querySelector('button')!)
    expect(h.touched).toEqual([])
    expect(newest).toEqual([['touch', { act: acts(last.data.view)[0], at: expect.any(Number) }]])
  })
})

describe('reports', () => {
  it('reports once per sig', () => {
    const h = host()
    const [a, b] = distinct(2)
    face(h.args(a.data))
    face(h.args(a.data))
    face(h.args(structuredClone(a.data))) // 내용이 같은 다른 것을 받아도
    expect(h.drawn).toEqual([react(a.data.sig)])
    expect(h.names).toEqual(['drawn'])
    // 칸의 크기가 바뀌었다는데 여전히 크기가 없다. 다시 살피지만 같은 답이므로 다시 알리지 않는다
    Watcher.fire()
    Watcher.fire()
    expect(h.drawn).toEqual([react(a.data.sig)])
    face(h.args(b.data))
    face(h.args(b.data))
    // 앞의 화면으로 돌아오면 다시 알린다. Python은 지금 화면에 대한 답을 기다린다
    face(h.args(a.data))
    expect(h.drawn).toEqual([react(a.data.sig), react(b.data.sig), react(a.data.sig)])
  })

  it('a screen React could not draw is reported once too', () => {
    const h = host()
    const wrong = changed(all.pages[1], 'wrong', (view) => (only(view, 'text')[0].fg = 'price'))
    face(h.args(wrong))
    face(h.args(wrong))
    face(h.args(structuredClone(wrong)))
    expect(h.drawn.length).toBe(1)
    expect(h.drawn[0].by).toBe('build01')
  })
})

describe('falling back to the BUILD 01 stage', () => {
  it('when the content differs the BUILD 01 stage is shown and the report says why', () => {
    const h = host()
    const page = paged
    const wrong = changed(page, 'wrong price', (view) => {
      const price = only(view, 'text').find((node) => node.amount !== null)!
      price.text = price.text.replace(/\d/, (digit) => (digit === '1' ? '2' : '1'))
    })
    const at = (page.data.view.expect as Fact[]).findIndex((fact) => fact[0] === 'text' && fact[4] !== null)
    face(h.args(wrong))
    expectOld(h, page.data.stage)
    expect(h.drawn).toEqual([build01('wrong price', [`content:${at}`])])
    expect(at).toBeGreaterThan(0)

    // 누르는 것은 그대로 된다. BUILD 01의 버튼에도 같은 일이 같은 차례로 적혀 있다
    for (const button of h.old()!.querySelectorAll('button')) press(button)
    expect(h.touched.map((touch) => touch.act)).toEqual(acts(page.data.view))
    expect(h.touched.map((touch) => touch.act)).toContain('page:1')

    // 다음 화면이 멀쩡하면 다시 React가 그린다. 새로 올리지 않는다
    face(h.args(page.data))
    expect(h.old()).toBeNull()
    expect(facts(h.stage()!)).toStrictEqual(page.data.view.expect)
    expect(h.drawn.at(-1)).toEqual(react(page.data.sig))
    expect(h.wrap.dataset.mounts).toBe('1')
    expect(Watcher.live.size).toBe(1)
  })

  it('a view of another version, or no view at all, is not drawn', () => {
    const h = host()
    const page = all.pages[1]
    face(h.args({ ...page.data, sig: 'v2', view: { ...page.data.view, v: 2 } }))
    expectOld(h, page.data.stage)
    expect(h.drawn.at(-1)).toEqual(build01('v2', ['version']))
    // 판이 다르면 그려 보지도 않는다. 모양까지 다른 view를 그리려다 멈추면 까닭이 error로 바뀌어 버린다
    const other = { v: 2, screens: [{ kind: 'menu' }] }
    for (const [sig, view] of [['none', undefined], ['null', null], ['v0', { ...page.data.view, v: 0 }], ['text', { ...page.data.view, v: '1' }], ['other shape', other]] as const) {
      face(h.args({ ...page.data, sig, view } as unknown as Data))
      expectOld(h, page.data.stage)
      expect(h.drawn.at(-1)).toEqual(build01(sig, ['version']))
    }
    face(h.args(page.data))
    expect(h.drawn.at(-1)).toEqual(react(page.data.sig))
    expect(h.wrap.dataset.mounts).toBe('1')
  })

  it('the reason is reported even when there is no BUILD 01 stage to show', () => {
    // 보여 줄 것이 없어도 Python은 까닭을 들어야 한다. 듣지 못하면 3초를 기다린 뒤에야 React를 끈다
    const h = host()
    const page = all.pages[1]
    face(h.args({ ...page.data, sig: 'empty v2', stage: '', view: { ...page.data.view, v: 2 } }))
    expect(h.drawn).toEqual([build01('empty v2', ['version'])])
    const wrong = changed(page, 'empty wrong', (view) => (only(view, 'text')[0].fg = 'price'))
    face(h.args({ ...wrong, stage: '' }))
    expect(h.drawn.at(-1)!.sig).toBe('empty wrong')
    expect(h.drawn.at(-1)!.why[0]).toMatch(/^content:\d+$/)
  })

  // 이름: view를 망가뜨리는 일. 모두 React가 그리다가 멈추는 것들이다
  const BROKEN: Record<string, (view: View) => void> = {
    'a piece of a kind nobody knows': (view) => ((only(view, 'text')[0] as { k: string }).k = 'video'),
    'a picture that is not in the table': (view) => (only(view, 'icon')[0].use = 'nothing'),
    'a box without its child': (view) => delete (only(view, 'box')[0] as { child?: unknown }).child,
    'a row without its children': (view) => delete (only(view, 'row')[0] as { children?: unknown }).children,
    'a wrapping text without its words': (view) => delete (only(view, 'text').find((node) => !node.nowrap) as { text?: unknown }).text,
    'no bar': (view) => delete (view as { bar?: unknown }).bar,
    'no area': (view) => delete (view as { area?: unknown }).area,
    'a pager without its count': (view) => delete (view.pager as { count?: unknown }).count,
    'no stage size': (view) => delete (view as { stage?: unknown }).stage,
  }

  it.each(Object.keys(BROKEN))('%s falls back instead of throwing', (key) => {
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => {})
    const h = host()
    const page = paged
    face(h.args(page.data))
    const broken = changed(page, key, BROKEN[key])
    expect(() => face(h.args(broken))).not.toThrow()
    expectOld(h, page.data.stage)
    expect(h.drawn.at(-1)!).toMatchObject({ v: 1, sig: key, by: 'build01', font: 'unseen' })
    expect(h.drawn.at(-1)!.why).toEqual([expect.stringMatching(/^error:.+/)])
    press(h.old()!.querySelector('button')!)
    expect(h.touched.map((touch) => touch.act)).toEqual([acts(page.data.view)[0]])
    // 그리다 멈춘 것은 그 화면뿐이다. 다음 화면은 같은 자리에서 다시 React가 그린다
    face(h.args(page.data))
    expect(h.drawn.at(-1)).toEqual(react(page.data.sig))
    expect(h.wrap.dataset.mounts).toBe('1')
    expect(quiet).toHaveBeenCalled()
  })

  it('a picture table with nothing in it falls back', () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const h = host()
    face(h.args({ ...paged.data, sig: 'no icons', icons: {} }))
    expectOld(h, paged.data.stage)
    expect(h.drawn.at(-1)!.why[0]).toMatch(/^error:/)
  })

  it('when React throws, the plain fallback draws the BUILD 01 stage', async () => {
    // 기대(expect)가 목록이 아니면 그린 뒤의 검사가 멈춘다. Guard가 잡지 못하는 곳이라 React는 그린 것을 모두 지운다
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const h = host()
    const page = paged
    face(h.args(page.data))
    const broken = changed(page, 'no expect', (view) => delete (view as { expect?: unknown }).expect)
    expect(() => face(h.args(broken))).not.toThrow()
    await settled()
    expectOld(h, page.data.stage)
    expect(h.old()!.parentElement).toBe(h.wrap) // React 없이 .wrap에 바로 놓았다
    expect(h.drawn.at(-1)!).toMatchObject({ v: 1, sig: 'no expect', by: 'build01', font: 'unseen' })
    expect(h.drawn.at(-1)!.why).toEqual([expect.stringMatching(/^error:.+/)])
    expect(Watcher.live.size).toBe(1) // 창에 맞추는 것은 이 무대에도 붙어 있다
    for (const button of h.old()!.querySelectorAll('button')) press(button)
    expect(h.touched.map((touch) => touch.act)).toEqual(acts(page.data.view))

    // 다음 화면에서는 React를 다시 올린다. 이때만 올린 횟수가 는다
    face(h.args(page.data))
    await settled()
    expect(h.old()).toBeNull()
    expect(facts(h.stage()!)).toStrictEqual(page.data.view.expect)
    expect(h.drawn.at(-1)).toEqual(react(page.data.sig))
    expect(h.wrap.dataset.mounts).toBe('2')
    expect(Watcher.live.size).toBe(1)
    h.touched.length = 0
    press(h.stage()!.querySelector('button')!)
    expect(h.touched.length).toBe(1)
  })

  it('when the face itself cannot be drawn at all, the plain fallback still draws every screen', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    vi.resetModules()
    vi.doMock('./Face.tsx', () => ({
      Face: () => {
        throw new Error('boom')
      },
    }))
    const { default: broken } = await import('./streamlit.tsx')
    const h = host()
    const [a, b] = distinct(2)
    for (const page of [a, b, a]) {
      expect(() => broken(h.args(page.data))).not.toThrow()
      await settled()
      expectOld(h, page.data.stage)
      expect(h.drawn.at(-1)).toEqual(build01(page.data.sig, ['error:boom']))
      h.touched.length = 0
      press(h.old()!.querySelector('button')!)
      expect(h.touched.map((touch) => touch.act)).toEqual([acts(page.data.view)[0]]) // 듣는 귀는 여전히 하나다
    }
    expect(h.wrap.children.length).toBe(1)
    vi.doUnmock('./Face.tsx')
    vi.resetModules()
  })

  it('when React cannot even be mounted, the BUILD 01 stage is there before the entry returns', async () => {
    vi.resetModules()
    vi.doMock('react-dom/client', () => ({
      createRoot: () => {
        throw new Error('no root')
      },
    }))
    const { default: broken } = await import('./streamlit.tsx')
    const h = host()
    const page = paged
    expect(() => broken(h.args(page.data))).not.toThrow()
    expectOld(h, page.data.stage)
    expect(h.drawn).toEqual([build01(page.data.sig, ['error:no root'])])
    press(h.old()!.querySelector('button')!)
    expect(h.touched.map((touch) => touch.act)).toEqual([acts(page.data.view)[0]])
    vi.doUnmock('react-dom/client')
    vi.resetModules()
  })

  it('never throws at its caller, whatever it is given', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const h = host()
    const page = all.pages[1]
    const stage = page.data.stage
    const odd: unknown[] = [undefined, null, 42, 'text', [], {}, { stage }, { view: null, stage, sig: 's' }, { view: {}, stage, sig: 's' },
      { view: { v: 1 }, stage, sig: 'only v' }, { view: { ...page.data.view, expect: 'x' }, stage, icons: page.data.icons, sig: 'x' },
      { ...page.data, stage: 42 }, { ...page.data, icons: null, sig: 'null icons' }]
    for (const data of odd) {
      expect(() => face(h.args(data as Data)), JSON.stringify(data)?.slice(0, 60)).not.toThrow()
      await settled()
      // 무대의 글을 받았으면 그것이 보인다. React가 그리지 못한 화면에 빈 칸은 없다
      const got = typeof data === 'object' && data !== null && (data as { stage?: unknown }).stage === stage
      if (got && !h.stage()) expectOld(h, stage)
      if (got) expect(h.stage() ?? h.old()).not.toBeNull()
    }
    face(h.args(page.data))
    await settled()
    expect(facts(h.stage()!)).toStrictEqual(page.data.view.expect)
    expect(h.drawn.at(-1)).toEqual(react(page.data.sig))
  })
})

// 여기서부터는 크기를 지어낸다. jsdom은 모든 크기를 0으로 답하므로, 브라우저가 답할 만한 값을 대신 넣는다.
// 넘친 것처럼, 글꼴이 다른 것처럼 꾸며서 검사가 어느 길로 가는지 본다.
type Zone = 'stage' | 'area' | 'pager' | 'bar'
type Fake = {
  wrap: number // 감싼 칸의 폭
  over: Partial<Record<Zone, [x: number, y: number]>> // 그 자리가 넘친 픽셀
  font: number // 잰 글의 폭이 Python이 계산한 폭의 몇 배인가
  probes: { text: string; cls: string; bold: boolean; nowrap: boolean; size: string; inStage: boolean; lang: string | null; hidden: boolean }[]
}

function sizes(view: View, fake: Partial<Fake> = {}): Fake {
  const all: Fake = { wrap: 960, over: {}, font: 1, probes: [], ...fake }
  const zone = (el: Element): Zone | null => (el.matches('main.stage2') ? 'stage'
    : el.matches('[data-zone="pager"]') ? 'pager'
      : el.matches('[data-track]') ? (el.parentElement!.getAttribute('data-zone') as Zone) : null)
  const room: Record<Zone, [number, number]> = { stage: [view.stage.w, view.stage.h], area: [1539, 752], pager: [261, 752], bar: [1824, 152] }
  const box = (el: Element): [number, number] => {
    const at = zone(el)
    return at ? room[at] : el.matches('.wrap') ? [all.wrap, 0] : [0, 0]
  }
  const more = (el: Element): [number, number] => all.over[zone(el) ?? 'stage'] ?? [0, 0]
  vi.spyOn(Element.prototype, 'clientWidth', 'get').mockImplementation(function (this: Element) { return box(this)[0] })
  vi.spyOn(Element.prototype, 'clientHeight', 'get').mockImplementation(function (this: Element) { return box(this)[1] })
  vi.spyOn(Element.prototype, 'scrollWidth', 'get').mockImplementation(function (this: Element) { return box(this)[0] + (zone(this) ? more(this)[0] : 0) })
  vi.spyOn(Element.prototype, 'scrollHeight', 'get').mockImplementation(function (this: Element) { return box(this)[1] + (zone(this) ? more(this)[1] : 0) })
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockImplementation(function (this: HTMLElement) {
    // 무대 바로 아래에 잠깐 놓이는 보이지 않는 글. 글꼴을 재 보는 것이다
    if (!this.hasAttribute('data-ghost') || !this.parentElement?.matches('main.stage2')) return 0
    const bold = this.hasAttribute('data-bold')
    all.probes.push({
      text: this.textContent ?? '', cls: this.className, bold, nowrap: this.hasAttribute('data-nowrap'), size: this.style.fontSize,
      inStage: true, lang: this.closest('[lang]')?.getAttribute('lang') ?? null, hidden: this.style.visibility === 'hidden' && this.getAttribute('aria-hidden') === 'true',
    })
    return view.probe.find((probe) => probe.bold === bold)!.w * all.font
  })
  return all
}

describe('the check before painting, with the sizes a browser would give', () => {
  const page = paged
  const { view, sig } = page.data

  it('with room for everything and the right font, React draws and says the font is ok', () => {
    sizes(view)
    const h = host()
    face(h.args(page.data))
    expect(h.stage()).not.toBeNull()
    expect(h.old()).toBeNull()
    expect(h.drawn).toEqual([react(sig, 'ok')])
  })

  const overs: [Zone, [number, number]][] = [['area', [0, 2]], ['area', [2, 0]], ['bar', [2, 0]], ['bar', [0, 2]], ['pager', [0, 2]], ['pager', [2, 0]], ['stage', [0, 2]], ['stage', [2, 0]]]
  it.each(overs)('two pixels over in the %s (%j) send the page to BUILD 01, before anything is shown', (zone, by) => {
    sizes(view, { over: { [zone]: by } })
    const h = host()
    face(h.args(page.data))
    expectOld(h, page.data.stage) // 함수가 돌아오기 전에 이미 바뀌어 있다. 넘친 그림은 한 번도 보이지 않는다
    expect(h.drawn).toEqual([build01(sig, [`over:${zone}`], 'ok')])
    press(h.old()!.querySelector('button')!)
    expect(h.touched.length).toBe(1)
  })

  it('one pixel over is forgiven, everywhere', () => {
    sizes(view, { over: { area: [1, 1], bar: [1, 1], pager: [1, 1], stage: [1, 1] } })
    const h = host()
    face(h.args(page.data))
    expect(h.drawn).toEqual([react(sig, 'ok')])
  })

  it('every place that is over is named, in the order of the page', () => {
    sizes(view, { over: { area: [0, 30], bar: [9, 0], pager: [5, 5], stage: [0, 40] }, font: 1.02 })
    const h = host()
    face(h.args(page.data))
    expectOld(h, page.data.stage)
    expect(h.drawn).toEqual([build01(sig, ['over:area', 'over:pager', 'over:bar', 'over:stage', 'font'], 'off')])
  })

  it.each([[1.006, 'off'], [0.994, 'off'], [1.02, 'off'], [1.004, 'ok'], [0.996, 'ok']] as const)('a text measured at %f of the width Python computed means the font is %s', (font, verdict) => {
    sizes(view, { font })
    const h = host()
    face(h.args(page.data))
    if (verdict === 'ok') {
      expect(h.stage()).not.toBeNull()
      expect(h.drawn).toEqual([react(sig, 'ok')])
    } else {
      // 글꼴이 다르면 Python이 계산한 자리가 맞지 않는다. 그 계산으로 놓은 BUILD 01의 그림을 보여 준다
      expectOld(h, page.data.stage)
      expect(h.drawn).toEqual([build01(sig, ['font'], 'off')])
    }
  })

  it('the font is measured inside the stage with the text rules, and nothing is left behind', () => {
    const english = all.pages.find((each) => each.data.view.lang === 'en' && each.data.view.pager)!
    const fake = sizes(english.data.view)
    const h = host()
    face(h.args(english.data))
    expect(h.drawn).toEqual([react(english.data.sig, 'ok')])
    // 재 볼 글마다 한 번. 무대 안에서(화면의 말이 적용된다), 글의 규칙(.tx)을 받고, 줄을 나누지 않고, 보이지 않게
    expect(fake.probes).toEqual(english.data.view.probe.map((probe) => ({
      text: probe.text, cls: 'tx', bold: probe.bold, nowrap: true, size: `${probe.px}px`, inStage: true, lang: 'en', hidden: true,
    })))
    expect(fake.probes.length).toBe(2)
    const stage = h.stage()!
    expect(stage.querySelectorAll(':scope > [data-ghost]').length).toBe(0) // 잰 뒤에는 치운다
    expect(facts(stage)).toStrictEqual(english.data.view.expect)
  })

  it('a stage that had no size is checked when its size comes', () => {
    const h = host()
    face(h.args(page.data))
    expect(h.drawn).toEqual([react(sig, 'unseen')]) // 가려진 탭처럼 크기가 없다. 넘침과 글꼴은 아직 못 봤다
    sizes(view)
    Watcher.fire()
    expect(h.stage()).not.toBeNull()
    expect(h.drawn).toEqual([react(sig, 'unseen'), react(sig, 'ok')])
    Watcher.fire() // 이미 본 화면은 크기가 또 바뀌어도 다시 알리지 않는다
    expect(h.drawn.length).toBe(2)

    vi.restoreAllMocks()
    const other = host()
    face(other.args(page.data))
    sizes(view, { over: { area: [0, 300] } })
    Watcher.fire()
    expectOld(other, page.data.stage)
    expect(other.drawn).toEqual([react(sig, 'unseen'), build01(sig, ['over:area'], 'ok')])
  })

  it('the stage is scaled to the width of the wrapper, whoever drew it', () => {
    const fake = sizes(view, { wrap: 960 })
    const h = host()
    face(h.args(page.data))
    // 무대는 1920x1080 그대로 두고 통째로 줄인다. 감싼 칸의 높이는 줄인 만큼. 지금의 얼굴 화면(views/face.py)과 같은 셈이다
    expect([h.stage()!.style.transform, h.wrap.style.height]).toEqual(['scale(0.5)', '540px'])
    fake.wrap = 480
    Watcher.fire()
    expect([h.stage()!.style.transform, h.wrap.style.height]).toEqual(['scale(0.25)', '270px'])

    // React가 그리지 못해서 나온 BUILD 01의 무대도 똑같이 맞춘다
    fake.over = { area: [0, 99] }
    face(h.args({ ...page.data, sig: 'over' }))
    expect([h.old()!.style.transform, h.wrap.style.height]).toEqual(['scale(0.25)', '270px'])
    fake.wrap = 1920
    Watcher.fire()
    expect([h.old()!.style.transform, h.wrap.style.height]).toEqual(['scale(1)', '1080px'])
    expect(Watcher.live.size).toBe(1)

    // 모아 보기에서 잴 때(bare)는 줄이지 않는다
    fake.over = {}
    fake.wrap = 700
    face(h.args({ ...page.data, sig: 'bare', bare: true }))
    expect([h.stage()!.style.transform, h.wrap.style.height]).toEqual(['scale(1)', '1080px'])
  })

  it('the plain fallback fits its stage to the wrapper too', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    const fake = sizes(view, { wrap: 1440 })
    const h = host()
    face(h.args(changed(page, 'no expect', (each) => delete (each as { expect?: unknown }).expect)))
    await settled()
    expect(h.old()!.parentElement).toBe(h.wrap)
    expect([h.old()!.style.transform, h.wrap.style.height]).toEqual(['scale(0.75)', '810px'])
    fake.wrap = 960
    Watcher.fire()
    expect([h.old()!.style.transform, h.wrap.style.height]).toEqual(['scale(0.5)', '540px'])
  })
})
