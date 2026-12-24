// 무대. 건네는 말, 부품이 놓이는 곳, 쪽 넘기기, 잠긴 줄을 이 차례로 놓는다. 틀이 놓은 차례와 같다.
//
// 무대는 칸(.hold2.fresh) 하나로 감싼다. 이 칸은 자리를 차지하지 않고, 바깥(Streamlit)에서 물려 내려오는 글꼴 값만 끊는다.
// 무대에 바로 all:initial을 쓰면 안 된다. 크롬은 lang을 보고 글꼴의 말을 정하는데(영어면 빈칸이 좁다), all:initial이 그것까지 지운다.
// 그러면 영어 화면에서 빈칸이 한글 화면의 폭(글자 크기 100에서 22.4가 아니라 28)이 되어, 글이 Python의 계산보다 1%쯤 넓어진다.

import type { RefCallback } from 'react'
import { IconTable } from '../layout/Icon.tsx'
import { px, vars } from '../layout/css.ts'
import type { Icons, View } from '../types.ts'
import { Area } from './Area.tsx'
import { LockedBar } from './LockedBar.tsx'
import { Pager } from './Pager.tsx'
import { SayStrip } from './SayStrip.tsx'

export function Stage({ view, icons, ref }: { view: View; icons: Icons; ref?: RefCallback<HTMLElement> }) {
  return (
    <IconTable value={icons}>
      <div ref={ref} className="hold2 fresh">
        <main
          className="stage2"
          lang={view.lang}
          data-screen={view.screen}
          data-page={view.page}
          data-pages={view.pages}
          data-v={view.v}
          data-need={JSON.stringify(view.need)}
          data-locked={JSON.stringify(view.locked)}
          data-said={JSON.stringify(view.said)}
          style={vars({ '--stage-w': px(view.stage.w), '--stage-h': px(view.stage.h) })}
        >
          {view.say ? <SayStrip node={view.say} /> : null}
          <Area runs={view.area} center={view.center} paged={view.pager !== null} />
          {view.pager ? <Pager pager={view.pager} /> : null}
          <LockedBar bar={view.bar} />
        </main>
      </div>
    </IconTable>
  )
}
