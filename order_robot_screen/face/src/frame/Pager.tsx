// 쪽 넘기기. 이전, 다음, 쪽수. 그리는 차례는 틀이 놓은 차례(이전, 다음, 쪽수)이고 자리는 CSS가 잡는다.
// 폭은 틀이 그랬듯 세 낱말(reserve) 가운데 가장 넓은 것으로 정한다. 그 낱말들은 보이지 않게 넣어 두기만 한다.

import { Box } from '../layout/Box.tsx'
import { px } from '../layout/css.ts'
import { Text } from '../layout/Text.tsx'
import type { PagerView } from '../types.ts'

export function Pager({ pager }: { pager: PagerView }) {
  const count = pager.count
  return (
    <nav className="pager" data-zone="pager">
      <span data-ghost="" aria-hidden="true">
        {pager.reserve.map((word, i) => (
          <span
            key={i}
            className="tx"
            data-bold={count.bold ? '' : undefined}
            data-nowrap=""
            style={{ fontSize: px(count.px), lineHeight: px(count.line) }}
          >
            {word}
          </span>
        ))}
      </span>
      {pager.prev ? <Box node={pager.prev} role="prev" /> : null}
      {pager.next ? <Box node={pager.next} role="next" /> : null}
      <Text node={count} role="count" />
    </nav>
  )
}
