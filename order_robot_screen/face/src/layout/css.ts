// 조각이 제 크기를 CSS에 넘길 때 쓰는 것. 숫자는 view에 적힌 설계값 그대로이고 여기서 셈하지 않는다.

import type { CSSProperties } from 'react'

/** 픽셀 값 */
export function px(value: number): string {
  return `${value}px`
}

/** CSS 변수(--이름)를 style에 넣는다. 변수는 안쪽 조각으로 물려 내려가므로, 조각마다 제 것을 빠짐없이 적는다 */
export function vars(values: Record<`--${string}`, string>): CSSProperties {
  return values as CSSProperties
}
