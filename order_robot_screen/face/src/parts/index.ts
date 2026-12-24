// 부품의 이름마다 그것을 그리는 것. 이름은 core/spec.py의 PARTS와 꼭 같아야 한다.

import { Pager } from '../frame/Pager.tsx'
import type { PartName } from '../types.ts'
import { Ask } from './Ask.tsx'
import { Cart } from './Cart.tsx'
import { Compare } from './Compare.tsx'
import { MenuCard } from './MenuCard.tsx'
import { MenuDetail } from './MenuDetail.tsx'
import { Notice } from './Notice.tsx'
import { OptionPicker } from './OptionPicker.tsx'
import { PayMethods } from './PayMethods.tsx'
import { PayWait } from './PayWait.tsx'
import { Qty } from './Qty.tsx'
import { Receipt } from './Receipt.tsx'
import { RobotFace } from './RobotFace.tsx'
import { SplitPay } from './SplitPay.tsx'

/** 줄을 놓는 부품 */
export const RUNS = {
  menu_card: MenuCard,
  menu_detail: MenuDetail,
  compare: Compare,
  option_picker: OptionPicker,
  qty: Qty,
  cart: Cart,
  ask: Ask,
  notice: Notice,
  pay_methods: PayMethods,
  split: SplitPay,
  pay_wait: PayWait,
  receipt: Receipt,
  face: RobotFace,
} satisfies Record<Exclude<PartName, 'pager'>, unknown>

/** 모든 부품. 설계서의 pager는 줄을 내지 않는다. 쪽 넘기기는 틀이 쪽수를 보고 놓으므로 틀의 것을 가리킨다 */
export const PARTS = { ...RUNS, pager: Pager } satisfies Record<PartName, unknown>
