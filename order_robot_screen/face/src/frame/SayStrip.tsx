// 건네는 말. 무대의 맨 위에 폭을 다 써서 놓인다.

import { Box } from '../layout/Box.tsx'
import type { BoxPiece } from '../types.ts'

export function SayStrip({ node }: { node: BoxPiece }) {
  return <Box node={node} zone="say" />
}
