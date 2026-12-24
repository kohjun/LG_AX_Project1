// 왼쪽과 오른쪽 끝으로 가른다. 오른쪽은 제 폭만큼, 왼쪽은 남은 폭을 쓴다.
// stack이면, 왼쪽이 남은 폭에 들어가지 않을 때 오른쪽을 아랫줄로 내린다.

import type { SplitPiece } from '../types.ts'
import { px, vars } from './css.ts'
import { Node } from './Node.tsx'

export function Split({ node }: { node: SplitPiece }) {
  return (
    <span
      className={`sp${node.middle ? ' middle' : ''}${node.stack ? ' stack' : ''}`}
      style={vars({ '--g': px(node.gap), '--lg': px(node.lineGap) })}
    >
      <span className="l"><Node node={node.left} /></span>
      <span className="r"><Node node={node.right} /></span>
    </span>
  )
}
