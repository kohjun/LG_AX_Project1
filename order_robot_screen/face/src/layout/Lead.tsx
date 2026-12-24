// 앞에 작은 것을 하나 두고, 나머지 폭을 뒤의 것이 쓴다.

import type { LeadPiece } from '../types.ts'
import { px, vars } from './css.ts'
import { Node } from './Node.tsx'

export function Lead({ node }: { node: LeadPiece }) {
  return (
    <span className="ld" style={vars({ '--g': px(node.gap) })}>
      <span className="first"><Node node={node.first} /></span>
      <span className="rest"><Node node={node.rest} /></span>
    </span>
  )
}
