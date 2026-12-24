// 잠긴 줄. 무대의 맨 아래에 늘 있다. 무엇이 놓일지는 Python이 주문의 상태만 보고 정했다.
// 바탕(footer)이 곧 틀이 놓은 잠긴 줄의 바탕이고, 그 안에 왼쪽의 버튼들과 오른쪽의 합계가 차례로 놓인다.

import { Node } from '../layout/Node.tsx'
import type { BarView } from '../types.ts'

export function LockedBar({ bar }: { bar: BarView }) {
  return (
    <footer className="bar" data-zone="bar" data-k="box" data-cls="bar">
      <div data-track="">
        <Node node={bar.buttons} />
        {bar.total ? <Node node={bar.total} /> : null}
      </div>
    </footer>
  )
}
