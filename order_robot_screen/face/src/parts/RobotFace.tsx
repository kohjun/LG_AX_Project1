// 손님이 없을 때의 얼굴. 눈은 가끔 깜빡인다(face.css의 .part.face. 움직임을 줄여 달라는 설정이면 깜빡이지 않는다).
// 줄의 속을 어떻게 늘어놓는지는 틀(frame.py)이 쌓은 나무 그대로다. 여기서 고쳐 놓지 않는다.

import { Nodes } from '../layout/Node.tsx'
import { Part, type PartProps } from './Part.tsx'

export function RobotFace({ index, blocks }: PartProps) {
  return (
    <Part name="face" index={index}>
      <Nodes nodes={blocks} />
    </Part>
  )
}
