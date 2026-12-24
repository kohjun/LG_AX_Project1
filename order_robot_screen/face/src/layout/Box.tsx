// 상자. 누르면 일어나는 일(act)이 있으면 버튼이다. 가리키는 상자는 맨 끝에 화살표를 둔다.

import type { ReactNode } from 'react'
import { Pointer } from '../frame/Pointer.tsx'
import type { BoxPiece } from '../types.ts'
import { px, vars } from './css.ts'
import { Node } from './Node.tsx'

/** role과 zone은 틀이 놓는 상자(쪽 넘기기의 화살표, 건네는 말)에만 준다 */
export function Box({ node, role, zone }: { node: BoxPiece; role?: string; zone?: string }) {
  const shared = {
    className: `bx${node.stretch ? ' stretch' : ''}${node.center ? ' center' : ''}${node.top ? ' top' : ''}`,
    'data-cls': node.cls,
    'data-pointed': node.pointed ? '' : undefined,
    'data-where': node.where || undefined,
    'data-lock': node.lock || undefined,
    'data-role': role,
    'data-zone': zone,
    style: vars({ '--py': px(node.pad[0]), '--px': px(node.pad[1]), '--mw': px(node.minW), '--mh': px(node.minH) }),
  }
  const inside: ReactNode = (
    <>
      <Node node={node.child} />
      {node.pointer ? <Pointer pointer={node.pointer} /> : null}
    </>
  )
  if (node.button) {
    return (
      <button type="button" {...shared} data-k="button" data-act={node.act} data-key={node.key} aria-label={node.label}>
        {inside}
      </button>
    )
  }
  return (
    <span {...shared} data-k="box" data-key={node.key || undefined} data-label={node.label || undefined}>
      {inside}
    </span>
  )
}
