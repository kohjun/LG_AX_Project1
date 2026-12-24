// 가상 세탁기가 한 일을 시간 순서대로 다시 보여 준다. 무엇을 할지는 여기서 정하지 않는다.

/** 일 하나를 화면에서 몇 초 동안 보여 줄까. 기다림은 짧게 건너뛴다. */
export function seconds(step) {
  const minutes = step.end - step.start;
  const [each, most] = step.action === "wait" ? [0.012, 5] : [0.11, 7];
  return Math.max(1.4, Math.min(most, minutes * each));
}

export class Player {
  constructor() {
    this.run = null;
    this.minute = 0;
    this.playing = false;
  }

  /** 새로 시작하거나, 도중에 버튼을 눌러 앞일이 달라진 결과를 이어받는다. */
  load(run) {
    this.run = run;
    this.minute = run.from;
    this.playing = run.playing;
    this.told = run.notes.filter(([minute]) => minute < run.from).length;
  }

  step() {
    return this.run?.steps.find((step) => step.start <= this.minute && this.minute < step.end) ?? null;
  }

  state() {
    if (!this.run) return "INITIAL";
    if (!this.playing) return this.run.state;
    return this.step()?.state ?? this.run.state;
  }

  /** 시간을 흘린다. 그 사이 온 소식과 끝났는지를 돌려준다. */
  tick(delta) {
    if (!this.run || !this.playing) return { notes: [], done: false };
    let left = delta;
    while (left > 0 && this.minute < this.run.total) {
      const step = this.step();
      if (!step) { this.minute = this.run.total; break; }
      const rate = (step.end - step.start) / seconds(step);
      const need = (step.end - this.minute) / rate;
      this.minute = need <= left ? step.end : this.minute + rate * left;
      left -= need;
    }
    const done = this.minute >= this.run.total;
    const upto = this.run.notes.filter(([minute]) => minute <= this.minute).length;
    const notes = this.run.notes.slice(this.told, upto);
    this.told = Math.max(this.told, upto);
    if (done) this.playing = false;
    return { notes, done };
  }

  skip() {
    if (this.run && this.playing) this.minute = this.run.total;
  }
}
