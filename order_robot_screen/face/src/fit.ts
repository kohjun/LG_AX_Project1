// 무대(1920x1080)를 감싼 칸(.wrap)의 폭에 맞춰 통째로 줄이거나 늘린다. 지금의 얼굴 화면(views/face.py)과 같은 셈이다.
// React가 그린 무대에도, BUILD 01의 무대에도 똑같이 쓴다.

import { useLayoutEffect, useRef } from 'react'

export type Fitted = { wrap: HTMLElement; stage: HTMLElement }

/** 무대를 칸에 맞춘다. 칸의 크기가 바뀌면 다시 맞추고 onSize를 부른다. 그만두는 함수를 돌려준다.
 *  w, h는 무대의 크기. 모르면(0) 무대에서 읽는다. bare이면 줄이지 않는다(모아 보기에서 잴 때) */
export function fit(wrap: HTMLElement, stage: HTMLElement, w: number, h: number, bare: boolean, onSize?: () => void): () => void {
  const apply = (): void => {
    const width = w > 0 ? w : stage.offsetWidth
    const height = h > 0 ? h : stage.offsetHeight
    if (!(width > 0)) return
    const k = bare ? 1 : wrap.clientWidth / width
    stage.style.transform = `scale(${k})`
    wrap.style.height = `${height * k}px`
  }
  apply()
  if (typeof ResizeObserver === 'undefined') return () => {}
  const watcher = new ResizeObserver(() => {
    apply()
    onSize?.()
  })
  watcher.observe(wrap)
  return () => watcher.disconnect()
}

/** 그린 뒤, 화면에 나오기 전에 무대를 맞춘다. find는 지금 그려진 칸과 무대를 찾아 준다. mark가 바뀌면 다시 찾는다 */
export function useFit(find: () => Fitted | null, w: number, h: number, bare: boolean, mark: string, onSize: () => void): void {
  const latest = useRef({ find, onSize })
  latest.current = { find, onSize }
  useLayoutEffect(() => {
    const found = latest.current.find()
    if (!found) return
    return fit(found.wrap, found.stage, w, h, bare, () => latest.current.onSize())
  }, [w, h, bare, mark])
}
