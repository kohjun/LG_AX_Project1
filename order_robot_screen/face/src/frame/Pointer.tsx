// 가리키는 화살표. 가리키는 상자의 맨 끝에 놓이고, 상자의 왼쪽 끝에서 dx만큼 떨어진 곳에 위아래 가운데로 그려진다.
// 여백에 둘지(gutter) 테두리에 걸칠지(edge)는 틀이 정해서 보낸다.

import { px } from '../layout/css.ts'
import { useIcon } from '../layout/Icon.tsx'
import type { PointerView } from '../types.ts'

export function Pointer({ pointer }: { pointer: PointerView }) {
  const [box, shape] = useIcon('point')
  return (
    <svg
      className="ic ptr"
      data-k="icon"
      data-icon="point"
      data-fg="ink"
      data-pointer={pointer.at}
      aria-hidden="true"
      viewBox={box}
      style={{ left: px(pointer.dx), width: px(pointer.w), height: px(pointer.h) }}
      dangerouslySetInnerHTML={{ __html: shape }}
    />
  )
}
