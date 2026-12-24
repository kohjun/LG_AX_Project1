// 결제가 끝난 뒤의 내역.
// 줄의 속을 어떻게 늘어놓는지는 틀(frame.py)이 쌓은 나무 그대로다. 여기서 고쳐 놓지 않는다.

import { Nodes } from '../layout/Node.tsx'
import { Part, type PartProps } from './Part.tsx'

export function Receipt({ index, blocks }: PartProps) {
  return (
    <Part name="receipt" index={index}>
      <Nodes nodes={blocks} />
    </Part>
  )
}
