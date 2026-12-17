/** Game states to test with, made from what the game API really sends. */

import type { PlayerState, PlayerView } from "../src/types.ts";
import example from "./example-state.json" with { type: "json" };

export const STATE = example as PlayerState;

/** When the example question was asked, in milliseconds. */
export const ASKED = Date.parse(STATE.now);

/** Change some of the example view. */
export function view(changes: Partial<PlayerView> = {}): PlayerView {
  return { ...STATE.view, ...changes };
}

const question = STATE.view.question!;

export const LOBBY = view({ phase: "lobby", round: null, question: null, answer_by: null });
export const CLOSED = view({
  version: 9,
  phase: "question_closed",
  question: { ...question, correct_option_id: "a" },
  answer_by: null,
  chosen_option_id: "a",
  correct: true,
  score: 1,
});
export const NEXT = view({
  version: 10,
  question: { ...question, question_id: "q2", number: 2 },
  answer_by: new Date(ASKED + 60_000).toISOString(),
  score: 1,
});
export const FINISHED = view({
  version: 20,
  phase: "finished",
  round: null,
  question: null,
  answer_by: null,
  score: 3,
  rank: 2,
});
