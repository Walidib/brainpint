/**
 * Keeps one player in one game.
 *
 * It asks for news every second or two, sends answers until they get
 * through, and counts down. It knows nothing about the page, which is
 * told whenever something changes.
 */

import type { Api, Ok, Reply } from "./api.ts";
import { ServerClock } from "./clock.ts";
import type { PlayerState, PlayerView } from "./types.ts";

/** Everything the page needs to show. */
export interface Shown {
  /** The game, or null until the first answer comes. */
  readonly view: PlayerView | null;
  /** What the player chose, even if it is still on its way. */
  readonly chosen: string | null;
  readonly sending: boolean;
  /** Whole seconds left to answer; null if nothing is being timed. */
  readonly seconds: number | null;
  /** Whether the player may still answer, as far as the phone knows. */
  readonly canAnswer: boolean;
  /** The connection has been down for more than a moment. */
  readonly lost: boolean;
  /** Why an answer was refused, if it was. */
  readonly message: string;
}

export interface Listener {
  /** Something to show has changed. */
  changed(shown: Shown): void;
  /** The game has expired, or this player isn't in it. */
  gone(message: string): void;
}

/** An answer on its way to the game API. */
interface Wanted {
  readonly questionId: string;
  readonly optionId: string;
}

const LOBBY_MS = 2000;
const PLAYING_MS = 1000;
const LONGEST_MS = 5000;
/** Added at random, so a whole room doesn't ask at the same instant. */
const SPREAD_MS = 200;

export class Game {
  readonly #api: Api;
  readonly #token: string;
  readonly #listener: Listener;
  readonly #clock = new ServerClock();
  #view: PlayerView | null = null;
  #wanted: Wanted | null = null;
  #sending = false;
  #message = "";
  #failures = 0;
  #stopped = false;
  /** Counts the times we have asked, to know the latest. */
  #asks = 0;
  #nextLook: ReturnType<typeof setTimeout> | undefined;
  #nextSecond: ReturnType<typeof setTimeout> | undefined;

  constructor(api: Api, token: string, listener: Listener) {
    this.#api = api;
    this.#token = token;
    this.#listener = listener;
  }

  /**
   * Begin, or carry on after a refresh.
   *
   * @param first - The answer to joining, if the player just has.
   */
  start(first?: Ok<PlayerState>): void {
    if (first) this.#take(first);
    if (first) this.#lookLater();
    else void this.#look();
    this.#changed();
  }

  /** Stop for good. */
  stop(): void {
    this.#stopped = true;
    this.pause();
  }

  /** Stop asking while nobody can see the page. */
  pause(): void {
    this.#asks += 1;
    clearTimeout(this.#nextLook);
    clearTimeout(this.#nextSecond);
  }

  /** Catch up at once: the phone was unlocked, or is back online. */
  resume(): void {
    if (this.#stopped || this.#isOver()) return;
    this.#changed();
    void this.#look();
  }

  /** Answer the open question, or change the answer. */
  choose(optionId: string): void {
    const question = this.#view?.question;
    if (!question || !this.#shown().canAnswer || this.#shown().chosen === optionId) return;
    this.#wanted = { questionId: question.question_id, optionId };
    this.#message = "";
    this.#changed();
    void this.#send();
  }

  #isOver(): boolean {
    return this.#view?.phase === "finished" || this.#view?.phase === "cancelled";
  }

  #shown(): Shown {
    const view = this.#view;
    const left = view?.answer_by ? Date.parse(view.answer_by) - this.#clock.now() : null;
    return {
      view,
      chosen: this.#wanted?.optionId ?? view?.chosen_option_id ?? null,
      sending: this.#wanted !== null,
      seconds: left === null ? null : Math.max(0, Math.ceil(left / 1000)),
      canAnswer: view?.phase === "question_open" && (left === null || left > 0),
      // One slow answer is nothing to worry anybody about.
      lost: this.#failures > 1,
      message: this.#message,
    };
  }

  #changed(): void {
    if (this.#stopped) return;
    this.#listener.changed(this.#shown());
    clearTimeout(this.#nextSecond);
    const by = this.#view?.answer_by;
    const left = by ? Date.parse(by) - this.#clock.now() : 0;
    // Wake just after the number on show changes.
    if (left > 0) this.#nextSecond = setTimeout(() => this.#changed(), (left % 1000) + 1);
  }

  /** Learn from a good answer, unless we already know something newer. */
  #take(reply: Ok<PlayerState>): void {
    const { now, view } = reply.body;
    this.#failures = 0;
    this.#clock.learn(now, reply.sent, reply.received);
    if (this.#view && view.version < this.#view.version) return;
    if (view.question?.question_id !== this.#view?.question?.question_id) this.#message = "";
    this.#view = view;
    const open = view.phase === "question_open" ? view.question?.question_id : null;
    if (this.#wanted && this.#wanted.questionId !== open) this.#wanted = null;
  }

  /**
   * Deal with any answer.
   *
   * @returns Whether the player is still in the game.
   */
  #hear(reply: Reply<PlayerState>): boolean {
    if (reply.kind === "ok") this.#take(reply);
    if (reply.kind === "lost") this.#failures += 1;
    if (reply.kind === "refused" && (reply.status === 401 || reply.status === 404)) {
      this.stop();
      this.#listener.gone(reply.message);
      return false;
    }
    return true;
  }

  /** Work out how long to wait before asking again. */
  #wait(reply?: Reply<PlayerState>): number {
    const usual = this.#view?.phase === "lobby" ? LOBBY_MS : PLAYING_MS;
    const slower = Math.min(usual * 2 ** Math.max(0, this.#failures - 1), LONGEST_MS);
    const asked = reply?.kind === "lost" ? reply.after : 0;
    return Math.max(slower, asked) + Math.random() * SPREAD_MS;
  }

  #lookLater(reply?: Reply<PlayerState>): void {
    clearTimeout(this.#nextLook);
    if (!this.#stopped && !this.#isOver()) {
      this.#nextLook = setTimeout(() => void this.#look(), this.#wait(reply));
    }
  }

  async #look(): Promise<void> {
    clearTimeout(this.#nextLook);
    this.#asks += 1;
    const ask = this.#asks;
    const reply = await this.#api.look(this.#token);
    // If we have paused or asked again since, that one carries on.
    if (this.#stopped || ask !== this.#asks) return;
    if (!this.#hear(reply)) return;
    this.#lookLater(reply);
    this.#changed();
  }

  /** Send answers one at a time, so that the latest always wins. */
  async #send(): Promise<void> {
    if (this.#sending) return;
    this.#sending = true;
    while (this.#wanted && !this.#stopped) {
      const wanted: Wanted = this.#wanted;
      const reply = await this.#api.answer(this.#token, {
        question_id: wanted.questionId,
        option_id: wanted.optionId,
      });
      if (this.#stopped || !this.#hear(reply)) break;
      if (reply.kind !== "lost" && this.#wanted === wanted) this.#wanted = null;
      if (reply.kind === "refused") this.#message = reply.message;
      this.#changed();
      if (reply.kind === "refused") void this.#look();
      if (reply.kind === "lost") {
        await new Promise((done) => setTimeout(done, this.#wait(reply)));
      }
    }
    this.#sending = false;
  }
}
