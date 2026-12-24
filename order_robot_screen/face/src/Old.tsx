// BUILD 01의 무대. Python(draw.py)이 그린 HTML을 그대로 놓는다. React가 그리지 못할 때 이것을 보여 준다.
// 여기에 넣는 글은 draw.py가 만든 것뿐이어야 한다. 다른 글을 HTML로 넣으면 안 된다.
// 감싼 칸(.hold2)은 자리를 차지하지 않는다. 무대는 지금의 얼굴 화면에서처럼 .wrap 바로 아래에 있는 것과 같다.

import type { RefCallback } from 'react'

export function Old({ html, ref }: { html: string; ref?: RefCallback<HTMLElement> }) {
  return <div ref={ref} className="hold2" dangerouslySetInnerHTML={{ __html: typeof html === 'string' ? html : '' }} />
}
