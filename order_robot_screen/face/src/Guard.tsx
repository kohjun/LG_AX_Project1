// React가 그리다가 멈추면 빈 화면 대신 fallback(BUILD 01의 무대)을 보여 주고, 까닭을 알린다.
// 화면(sig)이 바뀌면 다시 React로 그려 본다.

import { Component, type ReactNode } from 'react'
import { reason } from './check.ts'

type Props = { sig: string; fallback: ReactNode; onError: (message: string) => void; children: ReactNode }
type State = { sig: string; failed: boolean }

export class Guard extends Component<Props, State> {
  state: State = { sig: this.props.sig, failed: false }

  static getDerivedStateFromError(): Partial<State> {
    return { failed: true }
  }

  static getDerivedStateFromProps(props: Props, state: State): State | null {
    return props.sig === state.sig ? null : { sig: props.sig, failed: false }
  }

  componentDidCatch(error: unknown): void {
    this.props.onError(reason(error))
  }

  render(): ReactNode {
    return this.state.failed ? this.props.fallback : this.props.children
  }
}
