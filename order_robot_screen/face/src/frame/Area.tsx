// 부품이 놓이는 곳. 묶음(한 부품이 놓은 줄들)을 받은 차례대로 그 부품의 것으로 그린다.
// 쪽은 Python이 이미 나눴다. 여기서는 나누지 않는다.

import { RUNS } from '../parts/index.ts'
import type { Run } from '../types.ts'

/** center이면 위아래 가운데에 둔다(한 쪽뿐일 때). paged이면 오른쪽에 쪽 넘기기가 있다 */
export function Area({ runs, center, paged }: { runs: Run[]; center: boolean; paged: boolean }) {
  return (
    <div className="area" data-zone="area" data-center={center ? '' : undefined} data-paged={paged ? '' : undefined}>
      <div data-track="">
        {runs.map((run, i) => {
          const Made = Object.hasOwn(RUNS, run.name) ? RUNS[run.name as keyof typeof RUNS] : null
          if (!Made) throw new Error(`모르는 부품: ${run.name}`)
          return <Made key={i} index={run.part} blocks={run.blocks} />
        })}
      </div>
    </div>
  )
}
