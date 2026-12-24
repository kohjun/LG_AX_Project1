// 그린 것(DOM)이 view가 말한 그대로인지 본다. 순서 2에서 자리를 잴 때 읽을 표지(data-*)도 여기서 못박는다.
//
// 브라우저의 검사(check.ts)는 놓인 것의 목록(facts)만 견준다. 그 목록에 없는 것은 검사가 보지 못한다.
//     그림이 실제로 무엇을 그리는가(use)
//     자리를 잡는 값(pad, gap, lineGap, minW, minH, stretch, center, top, wrap, nowrap, line, middle, stack)
//     화살표의 자리(at, dx)
//     맨 바깥 칸(need, locked, said, lang, page, center)
//     버튼이 아닌 상자 안에 무엇이 들었는가
// 이것들은 여기서 view와 하나하나 견준다.
//
// 모든 쪽을 한 자리에 이어서 그린다. Streamlit이 화면이 바뀔 때마다 같은 함수를 다시 부르는 것과 같다.
// 그래서 앞 쪽의 것이 남아 있어도 여기서 걸린다.
// jsdom은 자리를 잡지 않으므로 크기와 넘침은 볼 수 없다. 다만 CSS 규칙이 무엇에 걸리는지는 셈해 준다.
// 그래서 face.css를 넣어 두고, 조각의 값이 그 규칙을 거쳐 제대로 닿는지 본다.

import { beforeAll, describe, expect, it, vi } from 'vitest'
import face from './streamlit.tsx'
import { fixtures, host, source, Watcher, type Host, type Page, type Zone } from './testing.ts'
import type { BoxPiece, Data, Icons, Piece, PointerView, View } from './types.ts'

const all = fixtures()
const CSS = source('face.css')
const SVG = 'http://www.w3.org/2000/svg'

type Note = (what: string) => void
/** 조각 하나와 그것을 그린 것. role은 쪽 넘기기에서의 자리 */
type Spot = { node: Piece; el: Element; zone: Zone; role?: string }
type Shot = { page: Page; view: View; icons: Icons; wrap: HTMLElement; stage: HTMLElement; spots: Spot[] }

const name = (el: Element): string => `<${el.tagName.toLowerCase()} class="${el.getAttribute('class') ?? ''}">`

/** 속성이 꼭 이 값이어야 한다. null이면 없어야 한다 */
function attr(bad: Note, el: Element, key: string, value: string | null): void {
  const got = el.getAttribute(key)
  if (got !== value) bad(`${name(el)} ${key} is ${JSON.stringify(got)}, not ${JSON.stringify(value)}`)
}

/** 적힌 속성이 이 이름들 안에 있어야 한다 */
function attrsWithin(bad: Note, el: Element, allowed: string[]): void {
  for (const key of el.getAttributeNames()) if (!allowed.includes(key)) bad(`${name(el)} has an unexpected ${key}`)
}

/** face.css와 조각의 style을 거쳐 셈한 값이 이래야 한다 */
function computed(bad: Note, el: Element, values: Record<string, string | string[]>): void {
  const style = getComputedStyle(el)
  for (const [key, value] of Object.entries(values)) {
    const got = style.getPropertyValue(key)
    if (!(Array.isArray(value) ? value.includes(got) : got === value)) bad(`${name(el)} ${key} computes to ${JSON.stringify(got)}, not ${JSON.stringify(value)}`)
  }
}

const px = (value: number): string => `${value}px`
const classes = (el: Element): string => [...el.classList].sort().join(' ')
const elementsOnly = (el: Element): boolean => [...el.childNodes].every((child) => child.nodeType === 1)

/** 조각마다 그것을 그린 것을 찾아 짝짓는다. 설계(4.3)의 모양과 다르면 적는다.
 *  나무를 따라 내려가며 짝지으므로, 빠지거나 겹치거나 차례가 바뀌거나 다른 상자에 들어가면 여기서 걸린다 */
function pairs(view: View, stage: Element, bad: Note): Spot[] {
  const out: Spot[] = []

  const go = (node: Piece, el: Element | undefined, zone: Zone, path: string, role?: string): void => {
    if (!el) return bad(`${path}: ${node.k} is not drawn`)
    out.push({ node, el, zone, role })
    const tag = el.tagName.toLowerCase()
    const kids = [...el.children]
    const shape = (wantTag: string, wantClasses: string[]): void => {
      if (tag !== wantTag || classes(el) !== [...wantClasses].sort().join(' ')) bad(`${path}: ${node.k} drawn as ${name(el)}`)
    }
    const flag = (on: boolean, word: string): string[] => (on ? [word] : [])
    switch (node.k) {
      case 'text':
        return shape('span', ['tx'])
      case 'icon':
        return shape('svg', ['ic'])
      case 'box': {
        shape(node.button ? 'button' : 'span', ['bx', ...flag(node.stretch, 'stretch'), ...flag(node.center, 'center'), ...flag(node.top, 'top')])
        if (!elementsOnly(el)) bad(`${path}: a box holds bare text`)
        if (kids.length !== (node.pointer ? 2 : 1)) bad(`${path}: a box holds ${kids.length} things`)
        return go(node.child, kids[0], zone, `${path}>child`)
      }
      case 'row':
      case 'col':
      case 'cols': {
        if (node.k === 'row') shape('span', ['rw', ...flag(node.wrap, 'flow')])
        if (node.k === 'col') shape('span', ['cl', ...flag(node.center, 'center')])
        if (node.k === 'cols') shape('span', ['cs'])
        if (!elementsOnly(el)) bad(`${path}: a ${node.k} holds bare text`)
        if (kids.length !== node.children.length) bad(`${path}: ${node.children.length} children drawn as ${kids.length}`)
        return node.children.forEach((child, i) => go(child, kids[i], zone, `${path}>${i}`))
      }
      case 'split':
      case 'lead': {
        if (node.k === 'split') shape('span', ['sp', ...flag(node.middle, 'middle'), ...flag(node.stack, 'stack')])
        else shape('span', ['ld'])
        const sides = node.k === 'split' ? ['l', 'r'] : ['first', 'rest']
        const halves = node.k === 'split' ? [node.left, node.right] : [node.first, node.rest]
        if (kids.length !== 2 || !elementsOnly(el)) bad(`${path}: a ${node.k} has ${kids.length} sides`)
        return halves.forEach((half, i) => {
          const side = kids[i]
          if (!side || side.tagName !== 'SPAN' || classes(side) !== sides[i] || side.children.length !== 1 || !elementsOnly(side) || side.attributes.length !== 1) {
            return bad(`${path}: the ${sides[i]} side of a ${node.k} is not one plain holder with one thing in it`)
          }
          go(half, side.children[0], zone, `${path}>${sides[i]}`)
        })
      }
    }
  }

  // 무대 바로 아래에는 건네는 말, 부품이 놓이는 곳, 쪽 넘기기, 잠긴 줄이 이 차례로 있다. 틀이 놓은 차례다
  const tops = [...stage.children]
  let at = 0
  if (view.say) go(view.say, tops[at++], 'say', 'say')

  const area = tops[at++]
  const track = area?.children[0]
  if (!area || area.tagName !== 'DIV' || classes(area) !== 'area' || area.children.length !== 1 || !track || track.tagName !== 'DIV') {
    bad('area: not a div.area with one track in it')
  } else {
    const sections = [...track.children]
    if (sections.length !== view.area.length) bad(`area: ${view.area.length} runs drawn as ${sections.length} sections`)
    view.area.forEach((run, n) => {
      const section = sections[n]
      if (!section || section.tagName !== 'SECTION') return bad(`area>${n}: the run is not drawn as a section`)
      if (section.children.length !== run.blocks.length) bad(`area>${n}: ${run.blocks.length} blocks drawn as ${section.children.length}`)
      run.blocks.forEach((block, i) => go(block, section.children[i], 'area', `area>${n}>${i}`))
    })
  }

  if (view.pager) {
    const nav = tops[at++]
    if (!nav || nav.tagName !== 'NAV' || classes(nav) !== 'pager') bad('pager: not a nav.pager')
    else {
      const kids = [...nav.children]
      let k = 1 // 맨 앞은 폭을 잡아 두는 보이지 않는 낱말들
      if (view.pager.prev) go(view.pager.prev, kids[k++], 'pager', 'pager>prev', 'prev')
      if (view.pager.next) go(view.pager.next, kids[k++], 'pager', 'pager>next', 'next')
      go(view.pager.count, kids[k++], 'pager', 'pager>count', 'count')
      if (kids.length !== k) bad(`pager: holds ${kids.length} things, not ${k}`)
    }
  }

  const bar = tops[at++]
  const inner = bar?.children[0]
  if (!bar || bar.tagName !== 'FOOTER' || classes(bar) !== 'bar' || bar.children.length !== 1 || !inner || inner.tagName !== 'DIV') {
    bad('bar: not a footer.bar with one track in it')
  } else {
    go(view.bar.buttons, inner.children[0], 'bar', 'bar>buttons')
    if (view.bar.total) go(view.bar.total, inner.children[1], 'bar', 'bar>total')
    if (inner.children.length !== (view.bar.total ? 2 : 1)) bad(`bar: holds ${inner.children.length} things`)
  }
  if (tops.length !== at) bad(`stage: holds ${tops.length} things, not ${at}`)
  return out
}

const boxes = (shot: Shot): (Spot & { node: BoxPiece })[] => shot.spots.filter((spot): spot is Spot & { node: BoxPiece } => spot.node.k === 'box')
const inButton = (el: Element): boolean => (el.parentElement?.closest('button') ?? null) !== null
const arrowOf = (box: Element): Element | null => box.querySelector(':scope > .ptr')

/** 브라우저가 읽고 다시 적은 그림. 표의 글과 그려진 것을 같은 꼴로 견주려고 쓴다 */
function redrawn(shape: string): string {
  const svg = document.createElementNS(SVG, 'svg')
  svg.innerHTML = shape
  return svg.innerHTML
}

// 시험의 이름: 쪽마다 살피는 일. 걸린 것을 bad로 적고, 살펴본 개수를 돌려준다
const CHECKS: Record<string, (shot: Shot, bad: Note) => number> = {
  'buttons carry act, key and aria-label; what is inside a button is hidden from readers': (shot, bad) => {
    let seen = 0
    for (const { node, el } of shot.spots) {
      seen += 1
      if (node.k === 'box') {
        if (node.button !== (el.tagName === 'BUTTON')) bad(`${name(el)} for a box with button=${node.button}`)
        attr(bad, el, 'type', node.button ? 'button' : null)
        attr(bad, el, 'data-act', node.button ? node.act : null) // 누르면 이 글이 그대로 Python으로 간다
        attr(bad, el, 'data-key', node.button || node.key ? node.key : null)
        attr(bad, el, 'aria-label', node.button ? node.label : null) // 버튼의 이름. 금액이 들어 있을 수 있다
        attr(bad, el, 'data-label', !node.button && node.label ? node.label : null)
        for (const key of ['role', 'tabindex', 'disabled', 'aria-hidden']) attr(bad, el, key, null)
      } else if (node.k === 'text') {
        if (node.owned !== inButton(el)) bad(`a text with owned=${node.owned} is ${inButton(el) ? 'inside' : 'outside'} a button`)
        attr(bad, el, 'aria-hidden', inButton(el) ? 'true' : null)
      } else if (node.k === 'icon') {
        if (node.owned !== inButton(el)) bad(`an icon with owned=${node.owned} is ${inButton(el) ? 'inside' : 'outside'} a button`)
        const named = node.label !== '' && !inButton(el) // 버튼 밖에서 이름이 있는 그림만 읽어 준다
        attr(bad, el, 'role', named ? 'img' : null)
        attr(bad, el, 'aria-label', named ? node.label : null)
        attr(bad, el, 'aria-hidden', named ? null : 'true')
      }
    }
    const drawn = [...shot.stage.querySelectorAll('button')]
    if (drawn.length !== boxes(shot).filter((spot) => spot.node.button).length) bad(`${drawn.length} buttons drawn`)
    for (const button of drawn) if (button.getAttribute('data-k') !== 'button') bad('a button without data-k="button"')
    return seen
  },

  'locked things carry data-lock; the stage lists need, locked and said': (shot, bad) => {
    const { view, stage } = shot
    for (const { node, el } of shot.spots) {
      const lock = node.k === 'text' || node.k === 'box' ? node.lock : ''
      attr(bad, el, 'data-lock', lock === '' ? null : lock)
    }
    const shown = [...new Set([...stage.querySelectorAll('[data-lock]')].map((el) => el.getAttribute('data-lock')))].sort()
    if (JSON.stringify(shown) !== JSON.stringify([...view.locked].sort())) bad(`data-lock shows ${shown}, the view says locked ${view.locked}`)
    for (const [key, value] of [['data-need', view.need], ['data-locked', view.locked], ['data-said', view.said]] as const) {
      const written = stage.getAttribute(key)
      if (written === null) bad(`the stage has no ${key}`)
      else if (JSON.stringify(JSON.parse(written)) !== JSON.stringify(value)) bad(`${key} is ${written}`)
    }
    return 1
  },

  'things without an Item never carry data-k': (shot, bad) => {
    const { view, stage } = shot
    // Item이 있는 것: 조각 가운데 글, 그림, 상자. 그리고 가리키는 화살표와 잠긴 줄의 바탕
    const real = new Set<Element>()
    for (const { node, el } of shot.spots) {
      const leaf = node.k === 'text' || node.k === 'icon' || node.k === 'box'
      if (leaf) real.add(el)
      if (leaf !== el.hasAttribute('data-k')) bad(`${name(el)} for a ${node.k} ${leaf ? 'has no' : 'has a'} data-k`)
      if (node.k === 'box' && node.pointer) {
        const arrow = arrowOf(el)
        if (arrow) real.add(arrow)
        else bad('a pointed box without its arrow')
      }
    }
    const bar = stage.querySelector('footer')
    if (bar) real.add(bar)
    const marked = [...stage.querySelectorAll('[data-k]')]
    for (const el of marked) if (!real.has(el)) bad(`${name(el)} carries data-k but stands for no Item`)
    if (marked.length !== real.size) bad(`${marked.length} things carry data-k, ${real.size} Items are drawn`)
    if (marked.length !== view.expect.length) bad(`${marked.length} things carry data-k, Python expects ${view.expect.length}`)
    // 폭을 잡아 두는 낱말, 감싼 칸, 낱말 조각에는 표지가 없다
    const plain = stage.querySelectorAll('[data-ghost], [data-ghost] *, [data-track], [data-zone="area"], [data-zone="pager"], section, .p, .w, .l, .r, .first, .rest')
    for (const el of plain) if (el.hasAttribute('data-k')) bad(`${name(el)} is not an Item but carries data-k`)
    if (shot.wrap.querySelectorAll('[data-k]').length !== marked.length) bad('something outside the stage carries data-k')
    return marked.length
  },

  'no element uses the class names of BUILD 01': (shot, bad) => {
    // BUILD 01의 CSS는 같은 곳에 함께 들어 있고, b, t, i, wrap, #stage로 고른다. React가 그 이름을 쓰면 그 규칙이 걸린다
    const drawn = [...shot.wrap.querySelectorAll('*')]
    for (const el of drawn) {
      for (const word of ['b', 't', 'i', 'wrap']) if (el.classList.contains(word)) bad(`${name(el)} uses the BUILD 01 class "${word}"`)
      if (el.hasAttribute('id')) bad(`${name(el)} has an id`)
    }
    return drawn.length
  },

  'texts, icons and boxes carry what the view says, and no attribute is written as "false"': (shot, bad) => {
    for (const { node, el, zone, role } of shot.spots) {
      if (node.k === 'text') {
        attrsWithin(bad, el, ['class', 'style', 'data-k', 'data-role', 'data-fg', 'data-px', 'data-bold', 'data-align', 'data-nowrap', 'data-where', 'data-lock', 'data-amount', 'aria-hidden'])
        attr(bad, el, 'data-k', 'text')
        attr(bad, el, 'data-role', role ?? null)
        attr(bad, el, 'data-fg', node.fg)
        attr(bad, el, 'data-px', String(node.px))
        attr(bad, el, 'data-bold', node.bold ? '' : null) // 있거나 없거나. CSS가 [data-bold]로 고른다
        attr(bad, el, 'data-align', node.align)
        attr(bad, el, 'data-nowrap', node.nowrap ? '' : null)
        attr(bad, el, 'data-where', node.where === '' ? null : node.where)
        attr(bad, el, 'data-amount', node.amount === null ? null : JSON.stringify(node.amount))
        if (el.textContent !== node.text) bad(`a text reads ${JSON.stringify(el.textContent)}, the view says ${JSON.stringify(node.text)}`)
      } else if (node.k === 'icon') {
        attrsWithin(bad, el, ['class', 'style', 'viewBox', 'data-k', 'data-icon', 'data-fg', 'data-label', 'data-icon-cls', 'role', 'aria-label', 'aria-hidden'])
        attr(bad, el, 'data-k', 'icon')
        attr(bad, el, 'data-icon', node.name)
        attr(bad, el, 'data-fg', node.fg)
        attr(bad, el, 'data-label', node.label === '' ? null : node.label)
        attr(bad, el, 'data-icon-cls', node.cls === '' ? null : node.cls)
        attr(bad, el, 'data-cls', null) // 그림에 data-cls가 붙으면 상자의 테두리 규칙이 걸린다
      } else if (node.k === 'box') {
        attrsWithin(bad, el, ['class', 'style', 'type', 'data-k', 'data-cls', 'data-pointed', 'data-where', 'data-lock', 'data-role', 'data-zone', 'data-act', 'data-key', 'data-label', 'aria-label'])
        attr(bad, el, 'data-k', node.button ? 'button' : 'box')
        attr(bad, el, 'data-cls', node.cls) // 빈 이름이어도 적는다
        attr(bad, el, 'data-pointed', node.pointed ? '' : null)
        attr(bad, el, 'data-where', node.where === '' ? null : node.where)
        attr(bad, el, 'data-zone', zone === 'say' && el.parentElement === shot.stage ? 'say' : null)
        attr(bad, el, 'data-role', role ?? null)
      } else {
        attrsWithin(bad, el, ['class', 'style']) // 늘어놓기만 하는 조각은 이름과 크기만 가진다
      }
    }
    const everything = [...shot.stage.querySelectorAll('*')]
    for (const el of everything) {
      for (const key of el.getAttributeNames()) {
        if (['false', 'undefined', 'null', 'NaN', '[object Object]'].includes(el.getAttribute(key) ?? '')) bad(`${name(el)} ${key}="${el.getAttribute(key)}"`)
      }
    }
    return shot.spots.length
  },

  'every icon draws the picture named by use, not by name': (shot, bad) => {
    let seen = 0
    for (const { node, el } of shot.spots) {
      if (node.k !== 'icon') continue
      seen += 1
      const [box, shape] = shot.icons[node.use]
      attr(bad, el, 'viewBox', box)
      if (el.innerHTML !== redrawn(shape)) bad(`the icon ${node.name} does not draw the picture of ${node.use}`)
      if (el.namespaceURI !== SVG || el.firstElementChild?.namespaceURI !== SVG) bad(`the icon ${node.name} is not SVG`)
    }
    return seen
  },

  'every layout field reaches the element the way face.css reads it': (shot, bad) => {
    for (const { node, el, role } of shot.spots) {
      const arrow = role === 'prev' || role === 'next' // 쪽 넘기기의 화살표는 폭을 틀이 정한다
      switch (node.k) {
        case 'text':
          computed(bad, el, {
            'font-size': px(node.px),
            'line-height': px(node.line),
            'white-space': node.nowrap ? 'nowrap' : 'normal',
            'text-align': node.align,
            'font-weight': node.bold ? '700' : '400',
          })
          break
        case 'icon':
          computed(bad, el, { width: px(node.w), height: px(node.h) })
          break
        case 'box':
          computed(bad, el, {
            position: 'relative', // 테두리를 덧그리는 ::after가 이 상자에 붙으려면
            isolation: 'isolate', // 그 ::after를 이 상자의 바탕 위, 속 아래에 그리려면
            'padding-top': px(node.pad[0]),
            'padding-bottom': px(node.pad[0]),
            'min-width': px(node.minW),
            'min-height': px(node.minH),
            'align-items': node.center ? 'center' : 'stretch',
            'justify-content': node.top ? 'flex-start' : 'center',
          })
          if (!arrow) computed(bad, el, { 'padding-left': px(node.pad[1]), 'padding-right': px(node.pad[1]), width: node.stretch ? '100%' : 'fit-content' })
          break
        case 'row':
          computed(bad, el, { display: 'flex', 'column-gap': px(node.gap), 'flex-wrap': node.wrap ? 'wrap' : ['', 'nowrap'] })
          if (node.wrap) computed(bad, el, { 'row-gap': px(node.lineGap) })
          break
        case 'col':
          computed(bad, el, { display: 'flex', 'flex-direction': 'column', 'row-gap': px(node.gap), 'align-items': node.center ? 'center' : 'stretch' })
          break
        case 'cols':
          computed(bad, el, { display: 'grid', 'column-gap': px(node.gap) })
          break
        case 'split':
          computed(bad, el, { 'column-gap': px(node.gap), 'align-items': node.middle ? 'center' : 'flex-start', 'flex-wrap': node.stack ? 'wrap' : ['', 'nowrap'] })
          if (node.stack) computed(bad, el, { 'row-gap': px(node.lineGap) })
          break
        case 'lead':
          computed(bad, el, { 'column-gap': px(node.gap) })
          break
      }
    }
    return shot.spots.length
  },

  'the pointer is the last thing in its box, placed by at and dx': (shot, bad) => {
    let seen = 0
    for (const { node, el } of boxes(shot)) {
      const arrow = arrowOf(el)
      if (!node.pointer) {
        if (arrow || node.pointed) bad('an arrow, or the pointed mark, on a box the view does not point at')
        continue
      }
      seen += 1
      if (!node.pointed) bad('a box with an arrow is not marked pointed')
      if (!arrow || arrow !== el.lastElementChild || arrow.tagName !== 'svg') {
        bad('the arrow is not the last thing in its box')
        continue
      }
      attrsWithin(bad, arrow, ['class', 'style', 'viewBox', 'data-k', 'data-icon', 'data-fg', 'data-pointer', 'aria-hidden'])
      if (classes(arrow) !== 'ic ptr') bad(`the arrow is drawn as ${name(arrow)}`)
      attr(bad, arrow, 'data-k', 'icon')
      attr(bad, arrow, 'data-icon', 'point')
      attr(bad, arrow, 'data-fg', 'ink')
      attr(bad, arrow, 'data-pointer', node.pointer.at) // 여백에 둘지 테두리에 걸칠지는 틀이 정했다
      attr(bad, arrow, 'aria-hidden', 'true')
      attr(bad, arrow, 'viewBox', shot.icons.point[0])
      if (arrow.innerHTML !== redrawn(shot.icons.point[1])) bad('the arrow does not draw the picture "point"')
      computed(bad, arrow, { position: 'absolute', left: px(node.pointer.dx), width: px(node.pointer.w), height: px(node.pointer.h), top: '50%' })
      computed(bad, arrow, { 'z-index': '1' }) // 테두리(::after)보다 위에. 테두리에 걸친 화살표가 가려지면 안 된다
    }
    if (shot.stage.querySelectorAll('.ptr, [data-pointer], [data-icon="point"]').length !== seen) bad('more arrows drawn than the view has')
    if (shot.stage.querySelectorAll('[data-pointed]').length !== boxes(shot).filter((spot) => spot.node.pointed).length) bad('the pointed mark is on the wrong number of boxes')
    return seen
  },

  'the stage, the zones and the tracks are where the pre-paint check and step 2 read them': (shot, bad) => {
    const { view, stage, wrap } = shot
    // .wrap > 물려받는 글꼴 값을 끊는 칸 > 무대
    const hold = stage.parentElement
    if (!hold || hold.parentElement !== wrap || classes(hold) !== 'fresh hold2' || wrap.children.length !== 1 || hold.children.length !== 1) bad('the stage is not alone in one holder in the wrapper')
    if (!wrap.classList.contains('face2')) bad('the wrapper lost its face2 class')
    attrsWithin(bad, stage, ['class', 'style', 'lang', 'data-screen', 'data-page', 'data-pages', 'data-v', 'data-need', 'data-locked', 'data-said'])
    if (stage.tagName !== 'MAIN' || classes(stage) !== 'stage2') bad(`the stage is ${name(stage)}`)
    attr(bad, stage, 'lang', view.lang)
    attr(bad, stage, 'data-screen', view.screen)
    attr(bad, stage, 'data-page', String(view.page))
    attr(bad, stage, 'data-pages', String(view.pages))
    attr(bad, stage, 'data-v', String(view.v))
    computed(bad, stage, { width: px(view.stage.w), height: px(view.stage.h), position: 'absolute', display: 'grid', overflow: 'hidden' })

    const zones = [...stage.querySelectorAll('[data-zone]')].map((el) => el.getAttribute('data-zone'))
    const want = [...(view.say ? ['say'] : []), 'area', ...(view.pager ? ['pager'] : []), 'bar']
    if (JSON.stringify(zones) !== JSON.stringify(want)) bad(`zones are ${zones}, not ${want}`)
    for (const el of stage.querySelectorAll('[data-zone]')) if (el.parentElement !== stage) bad(`the zone ${el.getAttribute('data-zone')} is not directly in the stage`)

    const area = stage.querySelector('[data-zone="area"]')!
    attrsWithin(bad, area, ['class', 'data-zone', 'data-center', 'data-paged'])
    attr(bad, area, 'data-center', view.center ? '' : null) // 한 쪽뿐이면 위아래 가운데에
    attr(bad, area, 'data-paged', view.pager ? '' : null)
    const bar = stage.querySelector('[data-zone="bar"]')!
    attrsWithin(bad, bar, ['class', 'data-zone', 'data-k', 'data-cls'])
    attr(bad, bar, 'data-k', 'box') // 잠긴 줄의 바탕은 틀이 놓은 Item이다
    attr(bad, bar, 'data-cls', 'bar')
    computed(bad, bar, { position: 'relative' })

    // 넘침은 여백이 없는 안쪽 칸에서 읽는다. 부품이 놓이는 곳에 하나, 잠긴 줄에 하나
    const tracks = [...stage.querySelectorAll('[data-track]')]
    if (tracks.length !== 2 || tracks[0].parentElement !== area || tracks[1].parentElement !== bar) bad('the two tracks are not the only child of the area and of the bar')
    for (const track of tracks) {
      attrsWithin(bad, track, ['data-track'])
      computed(bad, track, { 'padding-top': ['', '0px'], 'padding-left': ['', '0px'], height: '100%', display: 'flex' })
    }
    computed(bad, tracks[0], { 'flex-direction': 'column', 'justify-content': view.center ? 'safe center' : ['', 'normal', 'flex-start'] })

    const pager = stage.querySelector('[data-zone="pager"]')
    if (pager && view.pager) {
      attrsWithin(bad, pager, ['class', 'data-zone'])
      // 폭을 잡아 두는 세 낱말. 보이지 않고, 읽히지 않고, 쪽수의 글꼴로 적혀 있다
      const ghost = pager.children[0]
      if (!ghost?.hasAttribute('data-ghost') || ghost.getAttribute('aria-hidden') !== 'true') bad('the pager does not start with its hidden reserve words')
      else {
        computed(bad, ghost, { visibility: 'hidden', height: '0px', overflow: 'hidden' })
        const words = [...ghost.children]
        if (JSON.stringify(words.map((el) => el.textContent)) !== JSON.stringify(view.pager.reserve)) bad(`the reserve words read ${words.map((el) => el.textContent)}`)
        for (const word of words) {
          if (classes(word) !== 'tx') bad('a reserve word without the text rules (class tx)')
          attr(bad, word, 'data-bold', view.pager.count.bold ? '' : null)
          computed(bad, word, { 'font-size': px(view.pager.count.px), 'white-space': 'nowrap', 'font-weight': view.pager.count.bold ? '700' : '400' })
        }
      }
    }
    return 1
  },
}

const found: Record<string, string[]> = { 'the stage is the tree of the view, piece for piece, in the order the frame placed it': [] }
const looked: Record<string, number> = {}
const STRUCTURE = Object.keys(found)[0]

beforeAll(() => {
  vi.stubGlobal('ResizeObserver', Watcher)
  const h = host(CSS)
  for (const page of all.pages) {
    face(h.args(page.data))
    const stage = h.stage()
    if (!stage) {
      found[STRUCTURE].push(`${page.name}: React did not draw it`)
      continue
    }
    const note = (key: string): Note => (what) => (found[key] ??= []).push(`${page.name}: ${what}`)
    const spots = pairs(page.data.view, stage, note(STRUCTURE))
    looked[STRUCTURE] = (looked[STRUCTURE] ?? 0) + spots.length
    const shot: Shot = { page, view: page.data.view, icons: page.data.icons, wrap: h.wrap, stage, spots }
    for (const [key, check] of Object.entries(CHECKS)) looked[key] = (looked[key] ?? 0) + check(shot, note(key))
  }
})

describe('every fixture page, drawn one after another in the same place', () => {
  it.each([STRUCTURE, ...Object.keys(CHECKS)])('%s', (key) => {
    expect(looked[key]).toBeGreaterThan(0) // 하나도 살피지 않고 지나가면 안 된다
    expect((found[key] ?? []).slice(0, 12)).toEqual([])
  })

  it('every piece of every page was looked at', () => {
    let pieces = 0
    const count = (node: Piece): void => {
      pieces += 1
      if (node.k === 'box') count(node.child)
      else if (node.k === 'row' || node.k === 'col' || node.k === 'cols') node.children.forEach(count)
      else if (node.k === 'split') [node.left, node.right].forEach(count)
      else if (node.k === 'lead') [node.first, node.rest].forEach(count)
    }
    for (const { data } of all.pages) {
      const { view } = data
      if (view.say) count(view.say)
      view.area.forEach((run) => run.blocks.forEach(count))
      if (view.pager) [view.pager.prev, view.pager.next, view.pager.count].forEach((node) => node && count(node))
      count(view.bar.buttons)
      if (view.bar.total) count(view.bar.total)
    }
    expect(all.pages.length).toBeGreaterThan(400)
    expect(looked[STRUCTURE]).toBe(pieces)
  })
})

// 여기서부터는 화면 하나를 골라 값을 바꿔 본다. 묶음에 든 화면들이 우연히 같은 값만 써도 놓치지 않으려는 것이다.
// 바꾸는 값은 모두 검사(facts)가 보지 못하는 것이라, 기대(expect)는 그대로 두어도 React가 그린다.

function drawOne(data: Data): { h: Host; stage: HTMLElement; spots: Spot[] } {
  const h = host(CSS)
  face(h.args(data))
  const stage = h.stage()
  expect(h.drawn.at(-1)).toEqual({ v: 1, sig: data.sig, by: 'react', why: [], font: 'unseen' })
  if (!stage) throw new Error('React did not draw the changed view')
  const structure: string[] = []
  const spots = pairs(data.view, stage, (what) => structure.push(what))
  expect(structure).toEqual([])
  return { h, stage, spots }
}

/** 그 쪽을 베껴서 고친 것. sig를 바꿔 다른 화면으로 보이게 한다 */
function changed(pageName: string, change: (view: View) => void): Data {
  const page = all.pages.find((each) => each.name === pageName)
  if (!page) throw new Error(`no fixture page named ${pageName}`)
  const data = structuredClone(page.data)
  change(data.view)
  return { ...data, sig: `${data.sig} changed` }
}

/** 그 종류의 첫 조각 */
function first<K extends Piece['k']>(view: View, kind: K, fits: (node: Extract<Piece, { k: K }>) => boolean = () => true): Extract<Piece, { k: K }> {
  const walk = (node: Piece): Extract<Piece, { k: K }> | null => {
    if (node.k === kind && fits(node as Extract<Piece, { k: K }>)) return node as Extract<Piece, { k: K }>
    const inner = node.k === 'box' ? [node.child]
      : node.k === 'split' ? [node.left, node.right]
        : node.k === 'lead' ? [node.first, node.rest]
          : node.k === 'text' || node.k === 'icon' ? [] : node.children
    for (const each of inner) {
      const hit = walk(each)
      if (hit) return hit
    }
    return null
  }
  const tops: Piece[] = [...(view.say ? [view.say] : []), ...view.area.flatMap((run) => run.blocks), view.bar.buttons, ...(view.bar.total ? [view.bar.total] : [])]
  for (const top of tops) {
    const hit = walk(top)
    if (hit) return hit
  }
  throw new Error(`no ${kind} in this view`)
}

describe('a value the facts check cannot see still reaches the page', () => {
  const LIST = 'sample ko menu_list #0'

  it('pad is [y, x], and minW, minH, stretch, center and top each move the box', () => {
    let box!: BoxPiece
    const data = changed(LIST, (view) => {
      box = first(view, 'box', (node) => node.button && node.stretch && !node.center && !node.top)
      Object.assign(box, { pad: [7, 13], minW: 111, minH: 222, stretch: false, center: true, top: true })
    })
    const { spots } = drawOne(data)
    const el = spots.find((spot) => spot.node === box)!.el
    const style = getComputedStyle(el)
    expect([style.paddingTop, style.paddingRight, style.paddingBottom, style.paddingLeft]).toEqual(['7px', '13px', '7px', '13px'])
    expect([style.minWidth, style.minHeight]).toEqual(['111px', '222px'])
    expect([style.width, style.alignItems, style.justifyContent]).toEqual(['fit-content', 'center', 'flex-start'])
  })

  it('gap, lineGap, wrap, center, middle and stack each move their row, column or split', () => {
    const data = changed(LIST, (view) => {
      Object.assign(first(view, 'row', (node) => node.wrap), { gap: 31, lineGap: 17 })
      Object.assign(first(view, 'row', (node) => !node.wrap), { gap: 33, wrap: true, lineGap: 19 })
      Object.assign(first(view, 'split', (node) => !node.middle && !node.stack), { gap: 35, lineGap: 21, middle: true, stack: true })
      Object.assign(first(view, 'lead'), { gap: 37 })
    })
    const { stage } = drawOne(data)
    const gaps = (selector: string): string[] => [...stage.querySelectorAll(selector)].map((el) => `${getComputedStyle(el).columnGap} ${getComputedStyle(el).rowGap}`)
    expect(gaps('.rw.flow')).toContain('31px 17px')
    expect(gaps('.rw.flow')).toContain('33px 19px')
    expect(gaps('.sp.middle.stack')).toEqual(['35px 21px'])
    expect(getComputedStyle(stage.querySelector('.sp.middle.stack')!).alignItems).toBe('center')
    expect(getComputedStyle(stage.querySelector('.sp.middle.stack')!).flexWrap).toBe('wrap')
    expect([...stage.querySelectorAll('.ld')].map((el) => getComputedStyle(el).columnGap)).toContain('37px')

    const stacked = changed('sample ko face #0', (view) => {
      Object.assign(first(view, 'col', (node) => node.center), { gap: 41, center: false })
    })
    const col = drawOne(stacked).stage.querySelector('.cl')!
    expect([getComputedStyle(col).rowGap, getComputedStyle(col).alignItems]).toEqual(['41px', 'stretch'])

    const even = all.pages.find((page) => page.data.view.area.some((run) => run.blocks.some((block) => JSON.stringify(block).includes('"k":"cols"'))))!
    const cols = drawOne(changed(even.name, (view) => Object.assign(first(view, 'cols'), { gap: 43 }))).stage.querySelector('.cs')!
    expect(getComputedStyle(cols).columnGap).toBe('43px')
  })

  it('line and nowrap of a text, and the size of an icon, are the ones the view gives', () => {
    const data = changed(LIST, (view) => {
      const [loose, tight] = [first(view, 'text', (node) => !node.nowrap), first(view, 'text', (node) => node.nowrap)]
      Object.assign(loose, { line: 131, nowrap: true })
      Object.assign(tight, { line: 133, nowrap: false })
      Object.assign(first(view, 'icon'), { w: 61, h: 67 })
    })
    const { stage } = drawOne(data)
    const lines = [...stage.querySelectorAll('[data-k="text"]')].map((el) => `${getComputedStyle(el).lineHeight} ${getComputedStyle(el).whiteSpace}`)
    expect(lines).toContain('131px nowrap')
    expect(lines).toContain('133px normal')
    expect([...stage.querySelectorAll('svg[data-k="icon"]')].map((el) => `${getComputedStyle(el).width} ${getComputedStyle(el).height}`)).toContain('61px 67px')
  })

  it('an icon draws use even when name says something else', () => {
    const page = all.pages.find((each) => each.name === 'corner no picture ko #0')!
    const icon = first(page.data.view, 'icon', (node) => node.name !== node.use)
    expect([icon.name, icon.use]).toEqual(['cat-dessert', 'cat-other']) // 표에 없는 이름은 Python이 다른 그림으로 바꿔 보낸다
    const drawn = drawOne({ ...page.data, sig: 'no picture' }).stage.querySelector('svg[data-icon="cat-dessert"]')!
    expect(drawn.getAttribute('viewBox')).toBe(page.data.icons['cat-other'][0])
    expect(drawn.innerHTML).toBe(redrawn(page.data.icons['cat-other'][1]))

    // 이름은 그대로 두고 그릴 그림만 바꾼다. 목록(facts)은 이름만 적으므로 검사는 지나가지만, 그려지는 것은 바뀐다
    const data = changed(LIST, (view) => Object.assign(first(view, 'icon', (node) => node.name === 'pepper'), { use: 'check' }))
    const pepper = drawOne(data).stage.querySelector('svg[data-icon="pepper"]')!
    expect(pepper.getAttribute('viewBox')).toBe(data.icons.check[0])
    expect(pepper.innerHTML).toBe(redrawn(data.icons.check[1]))
    expect(pepper.innerHTML).not.toBe(redrawn(data.icons.pepper[1]))
  })

  it('the pictures in the table are all different, so a wrong one cannot pass for the right one', () => {
    const shapes = Object.values(all.icons).map(([, shape]) => redrawn(shape))
    expect(shapes.every((shape) => shape.length > 0)).toBe(true)
    expect(new Set(shapes).size).toBe(shapes.length)
  })

  it('the arrow follows at and dx, and its size', () => {
    const pointed = all.pages.find((page) => JSON.stringify(page.data.view).includes('"at":"gutter"'))!
    let pointer!: PointerView
    const data = changed(pointed.name, (view) => {
      pointer = first(view, 'box', (node) => node.pointer !== null).pointer!
      expect(pointer).toEqual({ at: 'gutter', dx: -42, w: 34, h: 48 })
      Object.assign(pointer, { at: 'edge', dx: -9, w: 21, h: 23 })
    })
    const arrow = drawOne(data).stage.querySelector('.ptr')!
    const style = getComputedStyle(arrow)
    expect(arrow.getAttribute('data-pointer')).toBe('edge')
    expect([style.left, style.width, style.height]).toEqual(['-9px', '21px', '23px'])
  })

  it('need, locked, said, lang, page, pages, screen and center are written from the view', () => {
    const data = changed(LIST, (view) => {
      Object.assign(view, { need: ['total', 'made-up'], locked: ['z', 'a'], said: [['paid', '', 1234567]], lang: 'en', page: 3, pages: 9, center: !view.center })
    })
    const original = all.pages.find((page) => page.name === LIST)!.data.view
    const { stage } = drawOne(data)
    expect(stage.getAttribute('data-need')).toBe('["total","made-up"]') // 차례도 그대로
    expect(stage.getAttribute('data-locked')).toBe('["z","a"]')
    expect(stage.getAttribute('data-said')).toBe('[["paid","",1234567]]') // 금액은 숫자 그대로. 쉼표도 단위도 붙이지 않는다
    expect([stage.getAttribute('lang'), stage.getAttribute('data-page'), stage.getAttribute('data-pages')]).toEqual(['en', '3', '9'])
    expect(stage.querySelector('[data-zone="area"]')!.hasAttribute('data-center')).toBe(!original.center)
    // 쪽수를 바꿔도 쪽 넘기기의 글은 Python이 쓴 것 그대로다. React는 쪽수로 글을 만들지 않는다
    expect(stage.querySelector('[data-role="count"]')!.textContent).toBe(original.pager!.count.text)
  })

  it('what sits in a box that is not a button stays in that box', () => {
    // 버튼이 아닌 상자의 마지막 조각을 상자 밖, 바로 뒤로 꺼낸다. 놓인 차례가 그대로라 목록(facts)은 같고 검사는 지나간다
    const page = all.pages.find((each) => each.data.view.area.some((run) => run.blocks.some(plainBoxOfMany)))
    expect(page, 'the fixtures need a plain box that holds several things').toBeTruthy()
    let home!: BoxPiece
    let moved!: Piece
    const data = changed(page!.name, (view) => {
      const run = view.area.find((each) => each.blocks.some(plainBoxOfMany))!
      const at = run.blocks.findIndex(plainBoxOfMany)
      home = run.blocks[at] as BoxPiece
      moved = (home.child as { children: Piece[] }).children.pop()!
      run.blocks.splice(at + 1, 0, moved)
    })
    const { spots } = drawOne(data) // React가 그렸다. 검사는 이 차이를 보지 못한다
    const [box, out] = [spots.find((spot) => spot.node === home)!.el, spots.find((spot) => spot.node === moved)!.el]
    expect(box.contains(out)).toBe(false)
    expect(box.nextElementSibling).toBe(out)
    expect(out.parentElement!.tagName).toBe('SECTION')
    // 고치지 않은 화면에서는 그 조각이 상자 안에 있다
    const before = drawOne({ ...page!.data, sig: 'not changed' })
    const original = page!.data.view.area.flatMap((run) => run.blocks).find(plainBoxOfMany)!
    const last = (original.child as { children: Piece[] }).children.at(-1)!
    expect(before.spots.find((spot) => spot.node === original)!.el.contains(before.spots.find((spot) => spot.node === last)!.el)).toBe(true)
  })
})

function plainBoxOfMany(node: Piece): node is BoxPiece {
  return node.k === 'box' && !node.button && !node.pointer && (node.child.k === 'row' || node.child.k === 'col') && node.child.children.length > 1
}

describe('the layout CSS and the BUILD 01 stage share one place', () => {
  it('no rule of face.css reaches into the BUILD 01 stage', () => {
    // React가 그리지 못한 화면은 같은 칸(.face2) 안에 BUILD 01의 무대로 나온다. 자리 잡는 규칙이 그 그림에 걸리면 안 된다
    const sheet = document.createElement('style')
    sheet.textContent = CSS
    document.head.appendChild(sheet)
    const selectors: string[] = []
    const collect = (rules: CSSRuleList): void => {
      for (const rule of rules) {
        if ('selectorText' in rule) selectors.push(...String(rule.selectorText).split(',').map((each) => each.trim()))
        else if ('cssRules' in rule) collect(rule.cssRules as CSSRuleList)
      }
    }
    collect(sheet.sheet!.cssRules)
    sheet.remove()
    expect(selectors.length).toBeGreaterThan(40)
    // 모든 것에 걸리는 첫 규칙(box-sizing, margin)은 BUILD 01의 CSS에도 똑같이 있다
    const reset = ['.face2 *', '.face2 ::before', '.face2 ::after', '.face2 *::before', '.face2 *::after']
    const rules = selectors.filter((selector) => !reset.includes(selector))
    expect(selectors.length - rules.length).toBe(3)

    const h = host()
    const hold = document.createElement('div')
    hold.className = 'hold2'
    h.wrap.appendChild(hold)
    const seen = new Set<string>()
    const hits: string[] = []
    for (const page of all.pages) {
      hold.innerHTML = page.data.stage
      for (const el of hold.querySelectorAll('*')) {
        const kind = `${el.tagName} ${el.getAttribute('class') ?? ''} ${el.getAttributeNames().join(' ')}`
        if (seen.has(kind)) continue
        seen.add(kind)
        for (const selector of rules) if (el.matches(selector)) hits.push(`${selector} reaches ${name(el)}`)
      }
    }
    expect(seen.size).toBeGreaterThan(20)
    expect(hits).toEqual([])
  })

  it('the border of a box is drawn under what the box holds, and the arrow over it', () => {
    // 테두리는 view.css()가 상자의 ::after에 그린다. 그대로 두면 속을 덮어서, 테두리에 걸친 글자(쉼표의 꼬리)가 가려진다.
    // BUILD 01은 상자, 속, 화살표의 차례로 그린다. jsdom은 ::after의 값을 셈해 주지 않으므로 규칙을 읽어서 본다
    const sheet = document.createElement('style')
    sheet.textContent = CSS
    document.head.appendChild(sheet)
    const rules = [...sheet.sheet!.cssRules].filter((rule): rule is CSSStyleRule => 'selectorText' in rule)
    const said = (selector: string, key: string): string[] =>
      rules.filter((rule) => rule.selectorText.split(',').map((each) => each.trim()).includes(selector)).map((rule) => rule.style.getPropertyValue(key))
    const got = [said('.bx', 'isolation'), said('.bx::after', 'z-index'), said('.ptr', 'z-index')]
    sheet.remove()
    expect(got).toEqual([['isolate'], ['-1'], ['1']])
  })

  it('the holder of the BUILD 01 stage takes no room and keeps the stage as BUILD 01 made it', () => {
    vi.stubGlobal('ResizeObserver', Watcher)
    const page = all.pages[1]
    const h = host(CSS)
    face(h.args({ ...page.data, sig: 'other version', view: { ...page.data.view, v: 2 } }))
    const old = h.old()!
    expect(old.parentElement!.className).toBe('hold2')
    expect(old.parentElement!.parentElement).toBe(h.wrap)
    expect(getComputedStyle(old.parentElement!).display).toBe('contents')
    const made = document.createElement('div')
    made.innerHTML = page.data.stage
    ;(made.firstElementChild as HTMLElement).style.transform = old.style.transform // 창에 맞추느라 붙인 것만 다르다
    expect(old.outerHTML).toBe(made.innerHTML)
  })
})
