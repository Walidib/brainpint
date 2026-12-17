import assert from "node:assert/strict";
import { beforeEach, mock, test } from "node:test";
import { ServerClock } from "../src/clock.ts";

/** This phone thinks it is ten minutes later than it is. */
const PHONE = Date.parse("2026-12-17T20:10:00Z");
const SLOW = 600_000;
const SERVER = PHONE - SLOW;

function at(time: number): string {
  return new Date(time).toISOString();
}

beforeEach(() => {
  mock.timers.reset();
  mock.timers.enable({ apis: ["Date"], now: PHONE });
});

test("a phone with the wrong time learns the right one", () => {
  const clock = new ServerClock();

  clock.learn(at(SERVER), PHONE - 100, PHONE + 100);

  assert.equal(clock.now(), SERVER);
  mock.timers.tick(5000);
  assert.equal(clock.now(), SERVER + 5000);
});

test("a slow answer doesn't replace a quick one", () => {
  const clock = new ServerClock();
  clock.learn(at(SERVER), PHONE - 50, PHONE + 50);

  // Nearly all of these four seconds were spent on the way back.
  clock.learn(at(SERVER + 100), PHONE, PHONE + 4000);

  assert.equal(clock.now(), SERVER);
});

test("a quick answer replaces a slow one", () => {
  const clock = new ServerClock();
  clock.learn(at(SERVER), PHONE, PHONE + 4000);
  assert.equal(clock.now(), SERVER - 2000);

  clock.learn(at(SERVER), PHONE, PHONE);

  assert.equal(clock.now(), SERVER);
});

test("the phone's clock being put right is noticed, even by a slow answer", () => {
  const clock = new ServerClock();
  clock.learn(at(SERVER), PHONE, PHONE);

  mock.timers.setTime(SERVER + 1000);
  clock.learn(at(SERVER + 1000), SERVER + 500, SERVER + 1500);

  assert.equal(clock.now(), SERVER + 1000);
});
