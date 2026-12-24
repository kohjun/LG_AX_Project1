// 글 하나(layout/Text.tsx). 글은 view에 적힌 글자 그대로 그려진다. 줄이 나뉠 수 있는 글은 낱말마다 한 덩어리로 싸서
// 빈칸과 줄바꿈에서만 나뉘게 하고, 줄을 나누지 않는 글은 통째로 한 덩어리다.
//
// 브라우저의 검사(facts)는 빈칸을 뺀 글을 견주므로 글 안의 빈칸은 보지 못한다. 그래서 여기서 글자 하나까지 견준다.
// 줄바꿈이 든 글은 오늘의 화면에는 없다(설계서가 받지 않는다). 그래도 그리는 쪽은 알고 있어야 하므로 따로 그려 본다.
// 줄이 실제로 어디서 나뉘는지는 jsdom으로 알 수 없다. 여기서 보는 것은 나뉠 수 있는 자리뿐이다.

import { flushSync } from 'react-dom'
import { createRoot } from 'react-dom/client'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { squeeze } from './facts.ts'
import { Text } from './layout/Text.tsx'
import face from './streamlit.tsx'
import { BLANKS, fixtures, host, only, source, squeezed, Watcher } from './testing.ts'
import type { TextPiece } from './types.ts'

const all = fixtures()

beforeAll(() => {
  vi.stubGlobal('ResizeObserver', Watcher)
})

/** 줄이 나뉠 수 있는 글이 설계대로 싸여 있는지. 틀린 것을 글로 돌려준다. 없으면 빈 목록 */
function wrapped(el: Element, text: string): string[] {
  const wrong: string[] = []
  const paragraphs = text.split('\n')
  const parts = [...el.childNodes]
  if (parts.length !== paragraphs.length * 2 - 1) return [`${paragraphs.length} paragraphs drawn as ${parts.length} nodes`]
  parts.forEach((part, n) => {
    if (n % 2 === 1) {
      // 문단 사이에는 줄바꿈 글자가 그대로 있다
      if (part.nodeType !== 3 || part.nodeValue !== '\n') wrong.push('paragraphs are not joined by the newline itself')
      return
    }
    const words = paragraphs[n / 2].split(' ')
    const inner = [...part.childNodes]
    if (!(part instanceof HTMLSpanElement) || part.className !== 'p' || part.attributes.length !== 1) return wrong.push('a paragraph is not a plain span.p')
    if (inner.length !== words.length * 2 - 1) return wrong.push(`${words.length} words drawn as ${inner.length} nodes`)
    inner.forEach((piece, i) => {
      if (i % 2 === 1) {
        // 낱말 사이에는 빈칸 하나가 그대로 있다. 줄은 여기서 나뉜다
        if (piece.nodeType !== 3 || piece.nodeValue !== ' ') wrong.push('words are not joined by one plain space')
        return
      }
      const word = words[i / 2]
      if (!(piece instanceof HTMLSpanElement) || piece.className !== 'w' || piece.attributes.length !== 1) return wrong.push('a word is not a plain span.w')
      if (piece.textContent !== word || piece.children.length !== 0) wrong.push(`the word ${JSON.stringify(word)} is drawn as ${JSON.stringify(piece.innerHTML)}`)
      if (/[ \n]/.test(piece.textContent ?? '')) wrong.push('a word holds a space or a newline, so a line could break inside it')
    })
  })
  return wrong
}

describe('every text of every fixture page', () => {
  const seen = { wrapping: 0, nowrap: 0, spaced: 0 }
  const wrong: Record<'same' | 'wrapping' | 'nowrap', string[]> = { same: [], wrapping: [], nowrap: [] }

  beforeAll(() => {
    const h = host()
    for (const page of all.pages) {
      face(h.args(page.data))
      const nodes = only(page.data.view, 'text')
      const drawn = [...h.stage()!.querySelectorAll('[data-k="text"]')]
      if (drawn.length !== nodes.length) wrong.same.push(`${page.name}: ${nodes.length} texts drawn as ${drawn.length}`)
      nodes.forEach((node, i) => {
        const el = drawn[i]
        if (!el) return
        if (el.textContent !== node.text) wrong.same.push(`${page.name}: ${JSON.stringify(node.text)} reads ${JSON.stringify(el.textContent)}`)
        if (node.nowrap) {
          seen.nowrap += 1
          if (node.text.includes(' ')) seen.spaced += 1
          if (el.childNodes.length !== 1 || el.firstChild!.nodeType !== 3 || el.children.length !== 0) wrong.nowrap.push(`${page.name}: ${JSON.stringify(node.text)} is drawn as ${el.innerHTML}`)
        } else {
          seen.wrapping += 1
          for (const what of wrapped(el, node.text)) wrong.wrapping.push(`${page.name}: ${JSON.stringify(node.text)}: ${what}`)
        }
      })
    }
  })

  it('every text reads exactly what the view says, blank for blank', () => {
    expect(seen.wrapping + seen.nowrap).toBeGreaterThan(5000)
    expect(wrong.same.slice(0, 12)).toEqual([])
  })

  it('a wrapping text is cut only at spaces and newlines', () => {
    expect(seen.wrapping).toBeGreaterThan(1000)
    expect(wrong.wrapping.slice(0, 12)).toEqual([])
  })

  it('a nowrap text is one piece', () => {
    expect(seen.nowrap).toBeGreaterThan(1000)
    expect(seen.spaced).toBeGreaterThan(100) // 빈칸이 든 글도 줄을 나누지 않으면 한 덩어리다
    expect(wrong.nowrap.slice(0, 12)).toEqual([])
  })
})

describe('one text, drawn alone', () => {
  let root: { unmount: () => void } | null = null
  afterEach(() => {
    root?.unmount()
    root = null
    document.body.innerHTML = ''
  })

  const piece = (text: string, more: Partial<TextPiece> = {}): TextPiece => ({
    k: 'text', text, px: 92, line: 120, bold: false, fg: 'ink', align: 'left', nowrap: false, where: '', lock: '', amount: null, owned: false, ...more,
  })
  const draw = (node: TextPiece): HTMLElement => {
    const box = document.createElement('div')
    document.body.appendChild(box)
    const made = createRoot(box)
    root = made
    flushSync(() => made.render(<Text node={node} />))
    expect(box.children.length).toBe(1)
    return box.children[0] as HTMLElement
  }

  it('a text with a newline is two paragraphs with the newline kept between them', () => {
    const text = '국물이 얼큰합니다\n밥은 따로 나옵니다'
    const el = draw(piece(text))
    expect(el.textContent).toBe(text)
    expect(wrapped(el, text)).toEqual([])
    expect([...el.querySelectorAll('.p')].map((p) => p.textContent)).toEqual(['국물이 얼큰합니다', '밥은 따로 나옵니다'])
    expect([...el.querySelectorAll('.w')].map((w) => w.textContent)).toEqual(['국물이', '얼큰합니다', '밥은', '따로', '나옵니다'])
    expect(squeeze(el.textContent ?? '')).toBe('국물이얼큰합니다밥은따로나옵니다') // 목록(facts)에는 Python과 같은 글이 적힌다
  })

  it('blank lines, and newlines at either end, are kept as they are', () => {
    for (const text of ['\n', 'a\n\nb', '\na b\n', 'a \n b']) {
      const el = draw(piece(text))
      expect(el.textContent, JSON.stringify(text)).toBe(text)
      expect(wrapped(el, text), JSON.stringify(text)).toEqual([])
      expect(el.querySelectorAll('.p').length).toBe(text.split('\n').length)
      root?.unmount()
      root = null
    }
  })

  it('repeated, leading and trailing spaces are kept', () => {
    const text = '  공기밥  추가   1,000원 '
    const el = draw(piece(text))
    expect(el.textContent).toBe(text)
    expect(wrapped(el, text)).toEqual([])
    expect([...el.querySelectorAll('.w')].map((w) => w.textContent)).toEqual(['', '', '공기밥', '', '추가', '', '', '1,000원', ''])
  })

  it('a word with no space in it is one piece, however long', () => {
    const text = 'Supercalifragilisticexpialidocious-매운-김치찌개-곱빼기'
    const el = draw(piece(text))
    expect(el.querySelectorAll('.w').length).toBe(1)
    expect(el.querySelector('.w')!.textContent).toBe(text)
    // 탭이나 좁은 빈칸은 낱말을 가르지 않는다. textsize.py의 wrap이 빈칸 글자에서만 가르기 때문이다
    const odd = draw(piece('a\tb\u00a0c\u3000d'))
    expect(odd.querySelectorAll('.w').length).toBe(1)
    expect(odd.textContent).toBe('a\tb\u00a0c\u3000d')
  })

  it('an empty text is drawn as an empty text', () => {
    const el = draw(piece(''))
    expect(el.textContent).toBe('')
    expect(wrapped(el, '')).toEqual([])
    root?.unmount()
    root = null
    const tight = draw(piece('', { nowrap: true }))
    expect(tight.textContent).toBe('')
    expect(tight.children.length).toBe(0)
  })

  it('a nowrap text is one piece even with spaces, a newline or odd blanks in it', () => {
    for (const text of ['합계 47,500원', ' ₩ 1,570,000 ', '1/14', 'a\nb', 'a  b\u00a0c']) {
      const el = draw(piece(text, { nowrap: true }))
      expect(el.childNodes.length, JSON.stringify(text)).toBe(1)
      expect(el.firstChild!.nodeType).toBe(3)
      expect(el.firstChild!.nodeValue).toBe(text)
      expect(el.hasAttribute('data-nowrap')).toBe(true)
      root?.unmount()
      root = null
    }
  })

  it('markup in a text is shown as text, never read as HTML', () => {
    const text = '<b>9,000원</b> & "반값" <img src=x onerror=alert(1)> &amp;'
    for (const nowrap of [false, true]) {
      const el = draw(piece(text, { nowrap }))
      expect(el.textContent).toBe(text)
      expect(el.querySelectorAll('b, img').length).toBe(0)
      root?.unmount()
      root = null
    }
  })

  it('size, line height, colour name, weight, alignment, place, lock and amount are written on the text itself', () => {
    const el = draw(piece('₩47,500', { px: 77, line: 101, bold: true, fg: 'price', align: 'right', nowrap: true, where: '잠긴 줄의 합계', lock: 'total', amount: ['total', '', 47500], owned: true }))
    // 글꼴 크기는 글 자신에 적는다. 영어 화면의 낱말 사이(em)가 이 크기를 따라가야 하기 때문이다
    expect([el.style.fontSize, el.style.lineHeight]).toEqual(['77px', '101px'])
    expect(el.className).toBe('tx')
    const attrs = Object.fromEntries(el.getAttributeNames().filter((key) => key !== 'style' && key !== 'class').map((key) => [key, el.getAttribute(key)]))
    expect(attrs).toEqual({
      'data-k': 'text', 'data-fg': 'price', 'data-px': '77', 'data-bold': '', 'data-align': 'right', 'data-nowrap': '',
      'data-where': '잠긴 줄의 합계', 'data-lock': 'total', 'data-amount': '["total","",47500]', 'aria-hidden': 'true',
    })
    root?.unmount()
    root = null
    const plain = draw(piece('안녕하세요'))
    expect(plain.getAttributeNames().sort()).toEqual(['class', 'data-align', 'data-fg', 'data-k', 'data-px', 'style'])
  })

  it('an amount is tagged with the very types Python sent: a number stays a number, a string a string', () => {
    const tag = (amount: TextPiece['amount']): string | null => {
      const el = draw(piece('1', { nowrap: true, amount }))
      const written = el.getAttribute('data-amount')
      root?.unmount()
      root = null
      return written
    }
    expect(tag(['line', 3, 14500])).toBe('["line",3,14500]')
    expect(tag(['price', 'M010', 9000])).toBe('["price","M010",9000]')
    expect(tag(['extra', 'G01:mild', 0])).toBe('["extra","G01:mild",0]')
    expect(tag(['share', 0, 15834])).toBe('["share",0,15834]')
    expect(tag(['total', '', 1570000])).toBe('["total","",1570000]') // 쉼표도 단위도 없다. 꾸민 글은 text에만 있다
    expect(tag(null)).toBeNull()
  })
})

describe('squeeze', () => {
  it("removes exactly the characters Python's str.split() takes for blanks", () => {
    const differs: number[] = []
    for (let code = 0; code <= 0xffff; code++) {
      if (code >= 0xd800 && code <= 0xdfff) continue // 짝을 이뤄야 글자가 되는 반쪽들
      const kept = squeeze(`a${String.fromCharCode(code)}b`) === `a${String.fromCharCode(code)}b`
      const gone = squeeze(`a${String.fromCharCode(code)}b`) === 'ab'
      if (BLANKS.has(code) ? !gone : !kept) differs.push(code)
    }
    expect(differs).toEqual([])
    expect(BLANKS.size).toBe(29)
    expect(squeeze('😀 1,000원\n\t끝 ')).toBe('😀1,000원끝')
    expect(squeeze('')).toBe('')
  })

  it('agrees with the copy the tests keep, on every text of the fixtures', () => {
    let texts = 0
    for (const page of all.pages) {
      for (const node of only(page.data.view, 'text')) {
        texts += 1
        expect(squeeze(node.text)).toBe(squeezed(node.text))
      }
    }
    expect(texts).toBeGreaterThan(5000)
  })
})

describe('the rules a text needs from face.css', () => {
  it('a wrapping text may break between its words, a nowrap text nowhere, and words stay whole', () => {
    // jsdom은 줄을 나누지 않는다. 다만 어느 규칙이 걸리는지는 셈해 주므로, 낱말 덩어리가 줄을 넘어가게 하는 규칙들이 붙어 있는지만 본다
    const h = host(source('face.css'))
    const page = all.pages.find((each) => only(each.data.view, 'text').some((node) => !node.nowrap && node.text.includes(' ')))!
    face(h.args(page.data))
    const stage = h.stage()!
    const loose = stage.querySelector('[data-k="text"]:not([data-nowrap])')!
    const tight = stage.querySelector('[data-k="text"][data-nowrap]')!
    expect(getComputedStyle(loose).whiteSpace).toBe('normal')
    expect(getComputedStyle(tight).whiteSpace).toBe('nowrap')
    const word = getComputedStyle(loose.querySelector('.w')!)
    expect([word.display, word.maxWidth, word.overflowWrap]).toEqual(['inline-block', '100%', 'anywhere'])
    expect(getComputedStyle(loose.querySelector('.p')!).display).toBe('block')
    expect(getComputedStyle(stage).wordBreak).toBe('keep-all') // 한글 낱말이 글자마다 나뉘지 않게
  })
})
