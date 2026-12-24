// 글 하나. 글은 view에 적힌 그대로 옮긴다. 금액도 Python이 쓴 글자 그대로이고, 여기서 다듬지 않는다.

import type { ReactNode } from 'react'
import type { TextPiece } from '../types.ts'
import { px } from './css.ts'

/** role은 쪽 넘기기가 자리를 잡을 때만 준다 */
export function Text({ node, role }: { node: TextPiece; role?: string }) {
  return (
    <span
      className="tx"
      data-k="text"
      data-role={role}
      data-fg={node.fg}
      data-px={node.px}
      data-bold={node.bold ? '' : undefined}
      data-align={node.align}
      data-nowrap={node.nowrap ? '' : undefined}
      data-where={node.where || undefined}
      data-lock={node.lock || undefined}
      data-amount={node.amount ? JSON.stringify(node.amount) : undefined}
      aria-hidden={node.owned ? true : undefined}
      style={{ fontSize: px(node.px), lineHeight: px(node.line) }}
    >
      {node.nowrap ? node.text : words(node.text)}
    </span>
  )
}

/** 줄이 나뉠 수 있는 글. 문단은 줄바꿈에서, 낱말은 빈칸에서 가른다(textsize.py의 wrap과 같다).
 *  낱말 하나가 한 덩어리라서 줄은 빈칸에서만 나뉘고, 한 줄보다 긴 낱말만 그 안에서 나뉜다.
 *  가른 자리의 줄바꿈과 빈칸도 그대로 넣으므로 적힌 글은 한 글자도 달라지지 않는다 */
function words(text: string): ReactNode[] {
  const out: ReactNode[] = []
  text.split('\n').forEach((paragraph, n) => {
    if (n > 0) out.push('\n')
    const line: ReactNode[] = []
    paragraph.split(' ').forEach((word, i) => {
      if (i > 0) line.push(' ')
      line.push(<span className="w" key={i}>{word}</span>)
    })
    out.push(<span className="p" key={n}>{line}</span>)
  })
  return out
}
