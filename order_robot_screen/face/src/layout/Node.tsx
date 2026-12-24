// 나무의 조각 하나를 그 종류에 맞는 것으로 그린다. 조각의 차례가 곧 그리는 차례다.

import type { Piece } from '../types.ts'
import { Box } from './Box.tsx'
import { Col } from './Col.tsx'
import { Cols } from './Cols.tsx'
import { Icon } from './Icon.tsx'
import { Lead } from './Lead.tsx'
import { Row } from './Row.tsx'
import { Split } from './Split.tsx'
import { Text } from './Text.tsx'

export function Node({ node }: { node: Piece }) {
  switch (node.k) {
    case 'text':
      return <Text node={node} />
    case 'icon':
      return <Icon node={node} />
    case 'box':
      return <Box node={node} />
    case 'row':
      return <Row node={node} />
    case 'col':
      return <Col node={node} />
    case 'cols':
      return <Cols node={node} />
    case 'split':
      return <Split node={node} />
    case 'lead':
      return <Lead node={node} />
    default:
      // 모르는 조각은 그리지 않고 멈춘다. 그러면 BUILD 01의 무대가 나온다
      throw new Error(`모르는 조각: ${String((node as { k?: unknown }).k)}`)
  }
}

/** 조각 여럿을 차례대로 */
export function Nodes({ nodes }: { nodes: Piece[] }) {
  return nodes.map((node, i) => <Node key={i} node={node} />)
}
