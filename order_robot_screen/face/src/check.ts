// 그린 무대를 화면에 내보내기 전에 살핀다. 하나라도 걸리면 React의 그림 대신 BUILD 01의 무대를 보여 준다.
//
//     version        view의 판이 다르다
//     content:N      그린 것이 Python이 말한 것과 N번째에서 달라진다
//     over:어디      넘쳤다(area, pager, bar, stage)
//     font           글꼴이 달라 글의 폭이 Python의 계산과 다르다
//     error:까닭     살피다가 멈췄다

import { facts, firstDifference } from './facts.ts'
import { VERSION, type Fact, type Font, type Probe, type View } from './types.ts'

export type Checked = { why: string[]; font: Font }

const SLACK = 1 // 넘침을 볼 때 봐주는 픽셀. 브라우저가 크기를 정수로 맞추느라 생기는 차이
const FONT_SLACK = 0.005 // 글의 폭이 이만큼(0.5%)보다 더 다르면 다른 글꼴로 본다

/** 까닭을 글로 */
export function reason(error: unknown): string {
  return error instanceof Error ? error.message : String(error)
}

/** 무대를 살펴 걸린 것(why)과 글꼴의 상태를 돌려준다. why가 비어 있으면 React의 그림을 써도 된다 */
export function check(stage: HTMLElement, view: View): Checked {
  if (!view || view.v !== VERSION) return { why: ['version'], font: 'unseen' }
  let told: Fact[]
  try {
    told = facts(stage)
  } catch (error) {
    return { why: [`error:${reason(error)}`], font: 'unseen' }
  }
  const at = firstDifference(told, view.expect)
  if (at >= 0) return { why: [`content:${at}`], font: 'unseen' }

  // 크기가 없으면(가려진 탭, 브라우저가 아닌 곳) 넘침과 글꼴은 볼 수 없다. 크기가 생기면 다시 본다
  if (!(stage.clientWidth > 0 && stage.clientHeight > 0)) return { why: [], font: 'unseen' }

  const why: string[] = []
  for (const el of stage.querySelectorAll('[data-track], [data-zone="pager"]')) {
    if (over(el)) why.push(`over:${el.closest('[data-zone]')?.getAttribute('data-zone') ?? ''}`)
  }
  if (over(stage)) why.push('over:stage')
  const font = fontOf(stage, view.probe)
  if (font === 'off') why.push('font')
  return { why, font }
}

function over(el: Element): boolean {
  return el.scrollWidth > el.clientWidth + SLACK || el.scrollHeight > el.clientHeight + SLACK
}

/** 재 볼 글을 무대 안에 보이지 않게 놓고 폭을 재서 Python이 계산한 폭과 견준다.
 *  무대 안이어야 화면의 말(lang)과 글의 규칙(.tx)이 그대로 적용된다 */
function fontOf(stage: HTMLElement, probes: Probe[]): Font {
  let font: Font = probes.length > 0 ? 'ok' : 'unseen'
  for (const probe of probes) {
    const span = document.createElement('span')
    span.className = 'tx'
    span.setAttribute('data-ghost', '')
    span.setAttribute('data-nowrap', '')
    span.setAttribute('aria-hidden', 'true')
    if (probe.bold) span.setAttribute('data-bold', '')
    span.style.cssText = `position:absolute;left:0;top:0;visibility:hidden;font-size:${probe.px}px`
    span.textContent = probe.text
    stage.appendChild(span)
    const width = span.offsetWidth // 무대를 줄여 놓아도 줄이기 전의 폭이 나온다
    span.remove()
    if (!(width > 0)) return 'unseen'
    if (Math.abs(width - probe.w) > probe.w * FONT_SLACK) font = 'off'
  }
  return font
}
