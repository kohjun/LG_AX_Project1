// 그린 것(DOM)에서, 놓인 것을 차례대로 적은 목록을 만든다. core/view.py의 facts_of와 같은 목록이 나와야 한다.
// Python이 보낸 view.expect와 견주어, 빠지거나 겹치거나 바뀐 것이 없는지 그리기 전에 본다.
// 금액은 적힌 그대로 견주기만 한다. 순서 2에서 자리를 재는 measure(root)도 여기에 둔다.

import type { Amount, Fact } from './types.ts'

// Python의 str.split()이 빈칸으로 치는 글자들
const BLANK = /[\t-\r\x1c-\x20\x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]/g

/** 빈칸과 줄바꿈을 모두 뺀 글. 줄이 어디서 나뉘든 같은 글이면 같게 나온다 */
export function squeeze(text: string): string {
  return text.replace(BLANK, '')
}

/** root 안에 그려진 것의 목록. data-k가 붙은 것만 본다 */
export function facts(root: ParentNode): Fact[] {
  const out: Fact[] = []
  const buttons = new Map<Element, number>() // 누를 곳: 이 목록에서의 번호

  /** 이것을 품은 가장 가까운 누를 곳이 목록에서 몇 번째인가. 없으면 -1 */
  const owner = (el: Element): number => {
    const button = el.parentElement?.closest('[data-k="button"]')
    return button ? buttons.get(button) ?? -1 : -1
  }

  for (const el of root.querySelectorAll('[data-k]')) {
    const kind = el.getAttribute('data-k')
    const read = (name: string): string => el.getAttribute(name) ?? ''
    if (kind === 'box' || kind === 'button') {
      if (kind === 'button') buttons.set(el, out.length)
      const label = read(kind === 'button' ? 'aria-label' : 'data-label')
      out.push([kind, read('data-cls'), read('data-act'), read('data-key'), label, read('data-lock'), read('data-where'),
        el.hasAttribute('data-pointed')])
    } else if (kind === 'text') {
      const written = el.getAttribute('data-amount')
      const amount = written === null ? null : (JSON.parse(written) as Amount)
      out.push(['text', squeeze(el.textContent ?? ''), read('data-where'), read('data-lock'), amount, read('data-fg'),
        Number(read('data-px')), el.hasAttribute('data-bold'), read('data-align'), owner(el)])
    } else if (kind === 'icon') {
      // 가리키는 화살표는 상자 안에 그려지지만 어느 버튼에도 들지 않는다
      const held = el.hasAttribute('data-pointer') ? -1 : owner(el)
      out.push(['icon', read('data-icon'), read('data-fg'), read('data-label'), read('data-icon-cls'), held])
    } else {
      throw new Error(`모르는 종류의 것이 그려짐: ${kind}`)
    }
  }
  return out
}

/** 두 목록이 처음으로 달라지는 자리. 같으면 -1 */
export function firstDifference(a: Fact[], b: Fact[]): number {
  const shared = Math.min(a.length, b.length)
  for (let i = 0; i < shared; i++) {
    if (JSON.stringify(a[i]) !== JSON.stringify(b[i])) return i
  }
  return a.length === b.length ? -1 : shared
}
