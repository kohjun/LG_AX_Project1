// 부품 하나가 화면에서 차지하는 테두리. 그 부품의 줄은 이 안에만 그려진다.
// 부품마다 다른 자리 잡기는 CSS에서 .part.이름으로 고른다(순서 2에서 고칠 곳).

import type { ReactNode } from 'react'
import type { PartName, Piece } from '../types.ts'

/** 부품이 받는 것. index는 설계서의 몇 번째 부품인가, blocks는 이번에 놓을 줄들.
 *  한 부품의 줄이 떨어져 놓이면 여러 번에 나눠 받으므로, 제 줄을 다 받았다고도 첫 줄을 받았다고도 여기면 안 된다 */
export type PartProps = { index: number; blocks: Piece[] }

export function Part({ name, index, children }: { name: PartName; index: number; children: ReactNode }) {
  return (
    <section className={`part ${name}`} data-part={name} data-part-index={index}>
      {children}
    </section>
  )
}
