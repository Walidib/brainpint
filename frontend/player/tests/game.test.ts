import assert from "node:assert/strict";
import { beforeEach, mock, test } from "node:test";
import type { Api, Lost, Ok, Refused, Reply } from "../src/api.ts";
import { Game, type Shown } from "../src/game.ts";
import type { AnswerRequest, PlayerState, PlayerView } from "../src/types.ts";
import { ASKED, CLOSED, FINISHED, LOBBY, NEXT, view } from "./example.ts";

const LOST: Lost = { kind: "lost", after: 0 };

function refusal(status: number, message = "No."): Refused {
  return { kind: "refused", status, reason: "no", message };
}

/** The game API, with answers that wait until the test lets them go. */
class FakeApi implements Api {
  /** What the next look finds, until it is changed. */
  now: PlayerView | Lost | Refused = view();
  looks = 0;
  readonly answers: { chosen: AnswerRequest; reply(with_: PlayerView | Lost | Refused): void }[] =
    [];

  #reply(found: PlayerView | Lost | Refused): Reply<PlayerState> {
    return "kind" in found ? found : ok(found);
  }

  join(): never {
    throw new Error("A game never joins.");
  }

  async look(): Promise<Reply<PlayerState>> {
    this.looks += 1;
    return this.#reply(this.now);
  }

  answer(_: string, chosen: AnswerRequest): Promise<Reply<PlayerState>> {
    return new Promise((resolve) => {
      this.answers.push({ chosen, reply: (found) => resolve(this.#reply(found)) });
    });
  }
}

/** A good answer, from a server whose clock agrees with the phone's. */
function ok(found: PlayerView): Ok<PlayerState> {
  const time = Date.now();
  const body = { now: new Date(time).toISOString(), view: found };
  return { kind: "ok", body, sent: time, received: time };
}

/** Let promises that are ready carry on. */
async function settle(): Promise<void> {
  for (let turn = 0; turn < 10; turn += 1) await Promise.resolve();
}

async function wait(ms: number): Promise<void> {
  // In small steps, so that one timer can lead to the next.
  for (let passed = 0; passed < ms; passed += 50) {
    mock.timers.tick(Math.min(50, ms - passed));
    await settle();
  }
}

function setUp(): { api: FakeApi; game: Game; seen: Shown[]; last(): Shown; gone: string[] } {
  const api = new FakeApi();
  const seen: Shown[] = [];
  const gone: string[] = [];
  const game = new Game(api, "t", {
    changed: (shown) => seen.push(shown),
    gone: (message) => gone.push(message),
  });
  return { api, game, seen, gone, last: () => seen.at(-1)! };
}

beforeEach(() => {
  mock.restoreAll();
  mock.timers.reset();
  mock.timers.enable({ apis: ["setTimeout", "Date"], now: ASKED });
  mock.method(Math, "random", () => 0);
});

test("it counts down to the server's closing time, a second at a time", async () => {
  const { game, seen, last } = setUp();
  game.start(ok(view()));
  assert.equal(last().seconds, 15);

  await wait(14_900);

  const counted = [...new Set(seen.map((shown) => shown.seconds))];
  assert.deepEqual(counted, [15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1]);
  assert.equal(last().canAnswer, true);
  await wait(150);
  assert.deepEqual([last().seconds, last().canAnswer], [0, false]);
});

test("a phone with the wrong time still counts down correctly", () => {
  const { game, last } = setUp();
  const state = { now: new Date(ASKED).toISOString(), view: view() };
  mock.timers.setTime(ASKED + 3_600_000);
  const time = Date.now();

  game.start({ kind: "ok", body: state, sent: time, received: time });

  assert.deepEqual([last().seconds, last().canAnswer], [15, true]);
});

test("a quiz the host runs has no countdown, but can be answered", () => {
  const { game, last } = setUp();

  game.start(ok(view({ answer_by: null })));

  assert.deepEqual([last().seconds, last().canAnswer], [null, true]);
});

test("it asks every second while playing, and stops when the game is over", async () => {
  const { api, game, last } = setUp();
  api.now = LOBBY;
  game.start(ok(LOBBY));
  await wait(4000);
  assert.equal(api.looks, 2);

  api.now = CLOSED;
  await wait(2000);
  assert.equal(last().view, CLOSED);
  const before = api.looks;
  await wait(3000);
  assert.equal(api.looks, before + 3);

  api.now = FINISHED;
  await wait(1000);
  const atTheEnd = api.looks;
  await wait(10_000);
  game.resume();
  assert.equal(api.looks, atTheEnd);
});

test("a refresh picks up the question, the choice and the score", async () => {
  const { api, game, last } = setUp();
  api.now = view({ chosen_option_id: "b", score: 4 });

  game.start();
  assert.equal(last().view, null);
  await settle();

  assert.deepEqual([last().chosen, last().view?.score, last().canAnswer], ["b", 4, true]);
});

test("a locked phone asks for nothing, and catches up when it is unlocked", async () => {
  const { api, game, last } = setUp();
  game.start(ok(view()));
  game.pause();
  await wait(20_000);
  assert.equal(api.looks, 0);

  api.now = NEXT;
  game.resume();
  await settle();

  assert.equal(last().view?.question?.question_id, "q2");
  await wait(1000);
  assert.equal(api.looks, 2);
});

test("an answer that comes after the phone is locked doesn't start it asking", async () => {
  const { api, game } = setUp();
  game.start();
  game.pause();

  await wait(10_000);

  assert.equal(api.looks, 1);
});

test("a tap shows at once, and is kept when the server has it", async () => {
  const { api, game, last } = setUp();
  game.start(ok(view()));

  game.choose("b");
  assert.deepEqual([last().chosen, last().sending], ["b", true]);
  assert.deepEqual(api.answers[0]!.chosen, { question_id: "q1", option_id: "b" });
  api.answers[0]!.reply(view({ version: 8, chosen_option_id: "b" }));
  await settle();

  assert.deepEqual([last().chosen, last().sending], ["b", false]);
  game.choose("b");
  assert.equal(api.answers.length, 1);
});

test("the last of several quick taps wins", async () => {
  const { api, game, last } = setUp();
  game.start(ok(view()));
  for (const option of ["a", "b", "c"]) game.choose(option);
  assert.equal(api.answers.length, 1);

  api.answers[0]!.reply(view({ version: 8, chosen_option_id: "a" }));
  await settle();
  assert.deepEqual([last().chosen, last().sending], ["c", true]);
  assert.equal(api.answers[1]!.chosen.option_id, "c");
  api.answers[1]!.reply(view({ version: 9, chosen_option_id: "c" }));
  await settle();

  assert.deepEqual([last().chosen, last().sending, api.answers.length], ["c", false, 2]);
});

test("an answer is sent again until it gets through", async () => {
  const { api, game, last } = setUp();
  game.start(ok(view()));
  game.choose("a");

  api.answers[0]!.reply(LOST);
  await wait(1100);
  assert.equal(api.answers.length, 2);
  api.answers[1]!.reply(view({ version: 8, chosen_option_id: "a" }));
  await settle();

  assert.deepEqual([last().chosen, last().sending], ["a", false]);
});

test("an answer is given up once its question has closed", async () => {
  const { api, game, last } = setUp();
  game.start(ok(view()));
  game.choose("b");
  api.now = { ...CLOSED, chosen_option_id: null, correct: false };
  await wait(1000);
  assert.deepEqual([last().chosen, last().sending], [null, false]);

  api.answers[0]!.reply(LOST);
  await wait(5000);

  assert.equal(api.answers.length, 1);
});

test("a refused answer is taken back, and the reason goes with the question", async () => {
  const { api, game, last } = setUp();
  game.start(ok(view()));
  game.choose("a");

  api.answers[0]!.reply(refusal(409, "Time is up for this question."));
  await settle();
  assert.deepEqual([last().chosen, last().message], [null, "Time is up for this question."]);

  api.now = NEXT;
  await wait(1000);
  assert.equal(last().message, "");
});

test("nothing can be chosen unless a question is open", async () => {
  const { api, game } = setUp();
  game.start(ok(CLOSED));
  game.choose("b");

  api.now = view({ version: 11 });
  await wait(1000);
  game.pause();
  mock.timers.setTime(ASKED + 15_001);
  game.choose("b");

  assert.equal(api.answers.length, 0);
});

test("an old view that arrives late is ignored", async () => {
  const { api, game, last } = setUp();
  game.start(ok(CLOSED));

  api.now = view();
  await wait(1000);

  assert.equal(last().view, CLOSED);
});

test("one lost answer says nothing, two say so, and it asks less often", async () => {
  const { api, game, last } = setUp();
  game.start(ok(view()));
  api.now = LOST;

  await wait(1000);
  assert.equal(last().lost, false);
  await wait(1000);
  assert.equal(last().lost, true);
  assert.notEqual(last().view, null);
  const before = api.looks;
  await wait(20_000);
  assert.ok(api.looks - before <= 6, `asked ${api.looks - before} times`);

  api.now = view();
  await wait(5000);
  assert.equal(last().lost, false);
});

test("a busy server is left alone for as long as it asks", async () => {
  const { api, game } = setUp();
  api.now = { kind: "lost", after: 4000 };
  game.start();
  await settle();

  await wait(3900);
  assert.equal(api.looks, 1);
  await wait(200);
  assert.equal(api.looks, 2);
});

test("a player who isn't in the game any more is told, and it stops", async () => {
  for (const status of [401, 404]) {
    const { api, game, seen, gone } = setUp();
    api.now = refusal(status, "Join it again.");
    game.start();
    await settle();
    const shown = seen.length;
    await wait(10_000);

    assert.deepEqual([gone, api.looks, seen.length], [["Join it again."], 1, shown]);
  }
});

test("a game that was left stays silent", async () => {
  const { api, game, seen } = setUp();
  game.start(ok(view()));
  game.choose("a");
  game.stop();
  const shown = seen.length;

  api.answers[0]!.reply(view({ version: 8, chosen_option_id: "a" }));
  await wait(5000);
  game.resume();

  assert.deepEqual([api.looks, seen.length], [0, shown]);
});
