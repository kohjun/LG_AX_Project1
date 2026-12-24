// 아래로 쌓는다. center이면 저마다 제 폭으로 가운데에 둔다.

import type { ColPiece } from '../types.ts'
import { px, vars } from './css.ts'
import { Nodes } from './Node.tsx'

export function Col({ node }: { node: ColPiece }) {
  return (
    <span className={node.center ? 'cl center' : 'cl'} style={vars({ '--g': px(node.gap) })}>
      <Nodes nodes={node.children} />
    </span>
  )
}
