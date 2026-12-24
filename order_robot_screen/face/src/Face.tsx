// 얼굴 화면. React로 무대를 그려 보고, 화면에 내보내기 전에 살핀다(check.ts).
// 조금이라도 걸리면 같은 자리에 BUILD 01의 무대를 보여 준다. 빈 화면은 없다.
// 누가 그렸는지, React가 아니면 왜인지는 onDrawn으로 알린다.

import { useCallback, useLayoutEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { check } from './check.ts'
import { useFit, type Fitted } from './fit.ts'
import { Stage } from './frame/Stage.tsx'
import { Guard } from './Guard.tsx'
import { Old } from './Old.tsx'
import { VERSION, type Data, type Drawn, type Font } from './types.ts'

type Bad = { sig: string; why: string[]; font: Font }

export function Face({ data, onDrawn }: { data: Data; onDrawn: (drawn: Drawn) => void }) {
  const hold = useRef<HTMLElement | null>(null) // 지금 그려진 무대를 감싼 칸(.hold2). 속은 React의 무대이거나 BUILD 01의 무대
  const keep = useCallback((el: HTMLElement | null): void => {
    hold.current = el
  }, [])
  const unseen = useRef(false) // 크기가 없어서 넘침과 글꼴을 아직 못 봤다
  const [bad, setBad] = useState<Bad | null>(null) // React로 그리지 못한 화면과 그 까닭

  const view = data.view
  let failed = bad !== null && bad.sig === data.sig ? bad : null
  if (!view || view.v !== VERSION) failed = { sig: data.sig, why: ['version'], font: 'unseen' } // 판이 다르면 그려 보지도 않는다
  const old = failed !== null

  /** 그려진 것을 살피고 알린다 */
  const look = (): void => {
    if (failed) {
      // BUILD 01의 무대가 비어 있어도 까닭은 알린다. 알리지 않으면 Python은 답을 기다리기만 한다
      onDrawn({ v: VERSION, sig: data.sig, by: 'build01', why: failed.why, font: failed.font })
      return
    }
    const el = hold.current?.firstElementChild
    if (!(el instanceof HTMLElement)) return
    if (!el.classList.contains('stage2')) return // 그리다 멈춰서 Guard가 BUILD 01을 보여 주는 중이다. 까닭은 곧 온다
    const found = check(el, view)
    unseen.current = found.why.length === 0 && found.font === 'unseen'
    if (found.why.length > 0) setBad({ sig: data.sig, why: found.why, font: found.font })
    else onDrawn({ v: VERSION, sig: data.sig, by: 'react', why: [], font: found.font })
  }

  const find = (): Fitted | null => {
    const wrap = hold.current?.parentElement
    const stage = hold.current?.firstElementChild
    return wrap && stage instanceof HTMLElement ? { wrap, stage } : null
  }
  // 가려져 있다가 크기가 생기면 그때 넘침과 글꼴을 본다. 걸리면 화면에 나오기 전에 바꿔 그리도록 바로 다시 그린다
  const sized = (): void => {
    if (unseen.current) flushSync(look)
  }
  useFit(find, view?.stage?.w ?? 0, view?.stage?.h ?? 0, data.bare === true, `${data.sig} ${old}`, sized)

  // 그린 뒤, 화면에 나오기 전에 살핀다. 여기서 걸리면 곧바로 BUILD 01의 무대로 다시 그린다
  useLayoutEffect(look, [data.sig, old])

  const build01 = <Old html={data.stage} ref={keep} />
  return (
    <Guard
      sig={data.sig}
      fallback={build01}
      onError={(message) => setBad({ sig: data.sig, why: [`error:${message}`], font: 'unseen' })}
    >
      {old ? build01 : <Stage view={view} icons={data.icons} ref={keep} />}
    </Guard>
  )
}
