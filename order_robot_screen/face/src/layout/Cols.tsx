// 같은 폭의 칸으로 나눈다. 높이는 가장 큰 칸에 맞춘다.

import type { ColsPiece } from '../types.ts'
import { px, vars } from './css.ts'
import { Nodes } from './Node.tsx'

export function Cols({ node }: { node: ColsPiece }) {
  return (
    <span className="cs" style={vars({ '--g': px(node.gap) })}>
      <Nodes nodes={node.children} />
    </span>
  )
}
