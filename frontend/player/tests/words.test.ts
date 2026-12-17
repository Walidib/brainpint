import assert from "node:assert/strict";
import { test } from "node:test";
import { Announcer, announcement, ordinal, standing, verdict } from "../src/words.ts";
import { CLOSED, FINISHED, LOBBY, NEXT, view } from "./example.ts";

test("places are written as people say them", () => {
  const written = [1, 2, 3, 4, 11, 12, 13, 21, 22, 101, 111].map(ordinal).join(" ");

  assert.equal(written, "1st 2nd 3rd 4th 11th 12th 13th 21st 22nd 101st 111th");
});

test("a question is read out with its options", () => {
  assert.equal(
    announcement(view()),
    "Question 1 of 2. How many players does a netball team have on court? " +
      "A: Seven. B: Five. C: Nine. D: Eleven.",
  );
});

test("a result says how it went, the answer and the score", () => {
  assert.equal(
    announcement(CLOSED),
    "Correct. The answer was A: Seven. You have 1 point, 1st place.",
  );
  assert.equal(verdict({ ...CLOSED, correct: false, chosen_option_id: "b" }), "Not this time");
  assert.equal(verdict({ ...CLOSED, correct: false, chosen_option_id: null }), "No answer this time");
  assert.equal(verdict({ ...CLOSED, correct: null }), "You're in for the next one");
  assert.equal(standing({ ...CLOSED, score: 0, rank: 4 }), "0 points, 4th place");
});

test("every other moment has something to say", () => {
  assert.equal(announcement(LOBBY), "You're in, Zoë. The quiz will start soon.");
  assert.equal(announcement(view({ phase: "round_intro" })), "Round 1 of 2: Warm up.");
  assert.equal(announcement(FINISHED), "The quiz is over. You came 2nd, with 3 points.");
  assert.equal(
    announcement({ ...FINISHED, phase: "cancelled" }),
    "The host ended the quiz early. You had 3 points.",
  );
});

test("each moment is announced once, however often others join or answer", () => {
  const announcer = new Announcer();

  assert.ok(announcer.next(LOBBY, false, ""));
  assert.equal(announcer.next({ ...LOBBY, version: 8 }, false, ""), null);
  assert.ok(announcer.next(view(), false, ""));
  assert.equal(announcer.next(view({ version: 8, chosen_option_id: "a" }), false, ""), null);
  assert.ok(announcer.next(CLOSED, false, ""));
  assert.equal(announcer.next(CLOSED, false, ""), null);
  assert.match(announcer.next(NEXT, false, "") ?? "", /^Question 2 of 2/);
});

test("trouble is announced once each time it happens", () => {
  const announcer = new Announcer();
  announcer.next(view(), false, "");

  assert.equal(announcer.next(view(), true, ""), "Connection lost. Reconnecting.");
  assert.equal(announcer.next(view(), true, ""), null);
  assert.equal(announcer.next(view(), false, ""), null);
  assert.equal(announcer.next(view(), true, ""), "Connection lost. Reconnecting.");
  assert.equal(announcer.next(view(), false, "Time is up."), "Time is up.");
  assert.equal(announcer.next(view(), false, "Time is up."), null);
});
