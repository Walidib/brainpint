/** Says what is happening in words, for the page and screen readers. */

import type { Option, PlayerView } from "./types.ts";

/** Write a place: 1st, 2nd, 3rd, 4th, 11th, 21st. */
export function ordinal(place: number): string {
  const teen = place % 100 > 10 && place % 100 < 14;
  const ending = teen ? "th" : (["th", "st", "nd", "rd"][place % 10] ?? "th");
  return `${place}${ending}`;
}

export function points(score: number): string {
  return `${score} point${score === 1 ? "" : "s"}`;
}

function option(view: PlayerView, id: string | null): Option | undefined {
  return view.question?.options.find((each) => each.option_id === id);
}

/** Say how a closed question went, for the player. */
export function verdict(view: PlayerView): string {
  if (view.correct === null) return "You're in for the next one";
  if (view.correct) return "Correct!";
  return view.chosen_option_id ? "Not this time" : "No answer this time";
}

/** Say where a player stands. */
export function standing(view: PlayerView): string {
  return `${points(view.score)}, ${ordinal(view.rank)} place`;
}

/**
 * Name the moment a player is at.
 *
 * A view's version also goes up when someone else joins or answers. This
 * only changes when there is something new to tell this player.
 */
export function moment(view: PlayerView): string {
  return [view.phase, view.round?.number, view.question?.question_id].join(":");
}

/** Say everything about a moment that a player can't see. */
export function announcement(view: PlayerView): string {
  const { round, question } = view;
  switch (view.phase) {
    case "lobby":
      return `You're in, ${view.nickname}. The quiz will start soon.`;
    case "round_intro":
      return round ? `Round ${round.number} of ${round.count}: ${round.title}.` : "";
    case "question_open": {
      if (!question) return "";
      const options = question.options.map(({ letter, text }) => `${letter}: ${text}.`).join(" ");
      return `Question ${question.number} of ${question.count}. ${question.prompt} ${options}`;
    }
    case "question_closed": {
      const right = option(view, question?.correct_option_id ?? null);
      const answer = right ? ` The answer was ${right.letter}: ${right.text}.` : "";
      return `${verdict(view).replace(/!$/, "")}.${answer} You have ${standing(view)}.`;
    }
    case "finished":
      return `The quiz is over. You came ${ordinal(view.rank)}, with ${points(view.score)}.`;
    case "cancelled":
      return `The host ended the quiz early. You had ${points(view.score)}.`;
  }
}

/** Decides what a screen reader should say, and says each thing once. */
export class Announcer {
  #moment = "";
  #lost = false;
  #message = "";

  /**
   * @param view - The game, or null before anything is known.
   * @param lost - Whether the connection is down.
   * @param message - Anything else the player needs to know.
   * @returns What to say now, or null for nothing new.
   */
  next(view: PlayerView | null, lost: boolean, message: string): string | null {
    const newlyLost = lost && !this.#lost;
    const newMessage = message !== this.#message && message !== "";
    this.#lost = lost;
    this.#message = message;
    if (view && moment(view) !== this.#moment) {
      this.#moment = moment(view);
      return announcement(view);
    }
    if (newMessage) return message;
    return newlyLost ? "Connection lost. Reconnecting." : null;
  }
}
