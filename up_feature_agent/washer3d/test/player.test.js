import assert from "node:assert/strict";
import { test } from "node:test";
import { Player, seconds } from "../src/player.js";

const step = (start, end, action, state) => ({ start, end, action, state });
const run = (more = {}) => ({
  id: 1, version: 1, from: 0, playing: true, hour: 22, total: 100, state: "END",
  steps: [step(0, 60, "wash", "RUNNING"), step(60, 90, "wait", "RESERVED"), step(90, 100, "spin", "SPINNING")],
  notes: [[60, "알림: 하나"], [100, "알림: 둘"]], ...more,
});
const play = (player, limit = 60) => {
  const notes = [];
  for (let t = 0; t < limit; t += 1 / 60) {
    const now = player.tick(1 / 60);
    notes.push(...now.notes);
    if (now.done) return { notes, time: t };
  }
  throw new Error("끝나지 않음");
};

test("끝까지 돌고, 소식은 차례대로 한 번씩만 온다", () => {
  const player = new Player();
  player.load(run());
  assert.equal(player.state(), "RUNNING");
  const { notes, time } = play(player);
  assert.deepEqual(notes.map(([minute]) => minute), [60, 100]);
  assert.equal(player.state(), "END");
  const wanted = run().steps.reduce((sum, one) => sum + seconds(one), 0);
  assert.ok(Math.abs(time - wanted) < 0.2, `${time} ${wanted}`);
  assert.deepEqual(player.tick(1), { notes: [], done: false });
});

test("도중에 멈췄다 이어도 지난 소식을 다시 알리지 않는다", () => {
  const player = new Player();
  player.load(run());
  while (player.minute < 70) player.tick(1 / 60);
  player.load(run({ version: 2, from: 70, playing: false, state: "PAUSE" }));
  assert.equal(player.state(), "PAUSE");
  player.tick(5);
  assert.equal(player.minute, 70);
  player.load(run({ version: 3, from: 70 }));
  assert.deepEqual(play(player).notes.map(([minute]) => minute), [100]);
});

test("건너뛰면 남은 소식을 모두 받고 끝난다", () => {
  const player = new Player();
  player.load(run());
  player.skip();
  const { notes, done } = player.tick(1 / 60);
  assert.equal(notes.length, 2);
  assert.ok(done);
});

test("한 일이 없는 기능도 바로 끝난다", () => {
  const player = new Player();
  player.load(run({ steps: [], notes: [], total: 0 }));
  assert.ok(player.tick(1 / 60).done);
});
