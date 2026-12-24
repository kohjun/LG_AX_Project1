// 담은 줄의 개수를 바꾸거나 빼기.
// 줄의 속을 어떻게 늘어놓는지는 틀(frame.py)이 쌓은 나무 그대로다. 여기서 고쳐 놓지 않는다.

import { Nodes } from '../layout/Node.tsx'
import { Part, type PartProps } from './Part.tsx'

export function Qty({ index, blocks }: PartProps) {
  return (
    <Part name="qty" index={index}>
      <Nodes nodes={blocks} />
    </Part>
  )
}
