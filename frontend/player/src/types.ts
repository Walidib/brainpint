/**
 * What the game API sends and expects.
 *
 * These mirror `PlayerState` and `PlayerView` in Python. A Python test
 * checks `tests/example-state.json` against the real thing, and the
 * tests here start from it, so the two can't drift apart unnoticed.
 */

export type Phase =
  | "lobby"
  | "round_intro"
  | "question_open"
  | "question_closed"
  | "finished"
  | "cancelled";

/** Extra time to answer, as a percentage of each question's time. */
export type ExtraTime = 0 | 50 | 100 | 200;

export interface Option {
  readonly letter: string;
  readonly option_id: string;
  readonly text: string;
}

export interface Question {
  readonly question_id: string;
  readonly number: number;
  readonly count: number;
  readonly kind: "multiple_choice" | "true_false";
  readonly prompt: string;
  readonly options: readonly Option[];
  /** Null while the question is open. */
  readonly correct_option_id: string | null;
}

export interface Round {
  readonly number: number;
  readonly count: number;
  readonly title: string;
  readonly category: string;
  readonly questions: number;
  readonly seconds: number | null;
}

export interface PlayerView {
  /** Goes up whenever anything about the game changes. */
  readonly version: number;
  readonly phase: Phase;
  readonly nickname: string;
  readonly round: Round | null;
  readonly question: Question | null;
  /** This player's own deadline; null if nothing is being timed. */
  readonly answer_by: string | null;
  readonly chosen_option_id: string | null;
  /** Null until the question closes, or if they joined after it did. */
  readonly correct: boolean | null;
  readonly score: number;
  readonly rank: number;
}

export interface PlayerState {
  /** The server's time when it answered. */
  readonly now: string;
  readonly view: PlayerView;
}

export interface Joined extends PlayerState {
  readonly token: string;
}

export interface JoinRequest {
  readonly code: string;
  readonly nickname: string;
  readonly join_key: string;
  readonly extra_time: ExtraTime;
}

export interface AnswerRequest {
  readonly question_id: string;
  readonly option_id: string;
}
