// 옆으로 늘어놓는다. wrap이면 자리가 모자랄 때 다음 줄로 넘긴다.

import type { RowPiece } from '../types.ts'
import { px, vars } from './css.ts'
import { Nodes } from './Node.tsx'

export function Row({ node }: { node: RowPiece }) {
  return (
    <span className={node.wrap ? 'rw flow' : 'rw'} style={vars({ '--g': px(node.gap), '--lg': px(node.lineGap) })}>
      <Nodes nodes={node.children} />
    </span>
  )
}
