// 그림 하나. 그림은 Python이 보낸 표(draw.py의 ICONS)에서 꺼낸다. 표는 코드에 적힌 것이고 설계서의 글이 아니다.

import { createContext, useContext } from 'react'
import type { IconPiece, Icons } from '../types.ts'
import { px } from './css.ts'

/** 그림의 표. 무대(Stage)가 넣어 준다 */
export const IconTable = createContext<Icons>({})

/** 그 이름의 그림. 표에 없으면 멈춘다. 그러면 BUILD 01의 무대가 나온다 */
export function useIcon(use: string): [box: string, shape: string] {
  const found = useContext(IconTable)[use]
  if (!found) throw new Error(`표에 없는 그림: ${use}`)
  return found
}

export function Icon({ node }: { node: IconPiece }) {
  const [box, shape] = useIcon(node.use)
  // 버튼 밖에서 이름이 있는 그림만 읽어 준다. 버튼 안의 것은 버튼의 이름이 대신한다
  const named = node.label !== '' && !node.owned
  return (
    <svg
      className="ic"
      data-k="icon"
      data-icon={node.name}
      data-fg={node.fg}
      data-label={node.label || undefined}
      data-icon-cls={node.cls || undefined}
      role={named ? 'img' : undefined}
      aria-label={named ? node.label : undefined}
      aria-hidden={named ? undefined : true}
      viewBox={box}
      style={{ width: px(node.w), height: px(node.h) }}
      dangerouslySetInnerHTML={{ __html: shape }}
    />
  )
}
