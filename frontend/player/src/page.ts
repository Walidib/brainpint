/** Puts the game on the page. It decides nothing about the game. */

import type { Shown } from "./game.ts";
import type { ExtraTime, Option, PlayerView } from "./types.ts";
import { Announcer, ordinal, points, standing, verdict } from "./words.ts";

/** The timer turns red for the last few seconds, as on the big screen. */
const URGENT = 5;
const MOST_OPTIONS = 4;
/** Longer answers than this can't share a line with "Your answer". */
const SHORT = 12;

const SCREENS = ["loading", "join", "lobby", "intro", "question", "over"] as const;
type Screen = (typeof SCREENS)[number];

/** What someone has typed into the form. */
export interface Form {
  readonly code: string;
  readonly nickname: string;
  readonly extraTime: ExtraTime;
}

/** Find an element that index.html always has. */
function find<T extends HTMLElement>(id: string, kind: new () => T): T {
  const found = document.getElementById(id);
  if (!(found instanceof kind)) throw new Error(`The page has no #${id}`);
  return found;
}

/** Set some text, leaving the page alone if it already says that. */
function write(element: Element, text: string): void {
  if (element.textContent !== text) element.textContent = text;
}

function say(id: string, text: string): void {
  write(find(id, HTMLElement), text);
}

/** One of the four answer buttons, which are used for every question. */
class OptionButton {
  readonly #item: HTMLElement;
  readonly #button: HTMLButtonElement;
  #option: Option | undefined;

  constructor(template: HTMLTemplateElement, chosen: (optionId: string) => void) {
    const copy = document.importNode(template.content, true);
    this.#item = copy.querySelector("li")!;
    this.#button = copy.querySelector("button")!;
    this.#button.addEventListener("click", () => {
      if (this.#option) chosen(this.#option.option_id);
    });
    find("options", HTMLElement).append(copy);
  }

  show(option: Option | undefined, shown: Shown): void {
    this.#option = option;
    this.#item.hidden = option === undefined;
    if (!option) return;
    const right = shown.view?.question?.correct_option_id ?? null;
    const isChosen = option.option_id === shown.chosen;
    const isRight = option.option_id === right;
    const isWrong = right !== null && isChosen && !isRight;

    let word = "";
    if (isRight) word = "Correct";
    else if (isChosen) word = shown.sending ? "Sending…" : "Your answer";

    const classes = this.#button.classList;
    classes.toggle("long", option.text.length > SHORT);
    classes.toggle("chosen", isChosen && right === null);
    classes.toggle("right", isRight);
    classes.toggle("wrong", isWrong);
    classes.toggle("faded", right !== null && !isRight && !isChosen);
    this.#button.setAttribute("aria-pressed", String(isChosen));
    // Not `disabled`, which would throw away a screen reader's place.
    this.#button.setAttribute("aria-disabled", String(!shown.canAnswer));

    const coaster = this.#button.querySelector(".coaster")!;
    coaster.className = `coaster ${option.letter.toLowerCase()}`;
    write(coaster, option.letter);
    write(this.#button.querySelector(".text")!, option.text);
    write(this.#button.querySelector(".word")!, word);
    this.#button.querySelector("use")!.setAttribute("href", isRight ? "#right" : "#wrong");
    this.#button.querySelector("svg")!.toggleAttribute("hidden", !isRight && !isWrong);
  }
}

export class Page {
  readonly #options: readonly OptionButton[];
  #announcer = new Announcer();

  /**
   * @param on - What to do when the player does something.
   */
  constructor(on: {
    join(form: Form): void;
    choose(optionId: string): void;
    again(): void;
  }) {
    const template = find("option", HTMLTemplateElement);
    this.#options = Array.from(
      { length: MOST_OPTIONS },
      () => new OptionButton(template, on.choose),
    );
    find("again", HTMLButtonElement).addEventListener("click", on.again);
    find("join-form", HTMLFormElement).addEventListener("submit", (event) => {
      event.preventDefault();
      const typed = new FormData(event.target as HTMLFormElement);
      on.join({
        code: String(typed.get("code")),
        nickname: String(typed.get("nickname")),
        extraTime: Number(typed.get("extra")) as ExtraTime,
      });
    });
  }

  /** Ask who wants to play, and which game if we don't know. */
  askToJoin(code: string, problem = ""): void {
    this.#announcer = new Announcer();
    find("code", HTMLInputElement).value = code;
    find("player", HTMLElement).hidden = true;
    find("reconnecting", HTMLElement).hidden = true;
    this.#show("join");
    this.#title("Join the quiz");
    this.explain(problem);
  }

  /** Show that we are waiting to hear whether they are in. */
  joining(busy: boolean): void {
    const button = find("join-form", HTMLFormElement).querySelector("button")!;
    button.setAttribute("aria-disabled", String(busy));
    write(button, busy ? "Joining…" : "Join");
  }

  /**
   * Say why they couldn't join.
   *
   * @param problem - What to tell them; empty to clear it.
   * @param field - The box to change. Moving to it makes a screen
   *   reader read the problem; otherwise it is announced.
   */
  explain(problem: string, field?: "code" | "nickname"): void {
    find("join-error", HTMLElement).hidden = problem === "";
    say("join-error", problem);
    for (const name of ["code", "nickname"] as const) {
      find(name, HTMLInputElement).setAttribute("aria-invalid", String(name === field));
    }
    if (field) find(field, HTMLInputElement).focus();
    else if (problem) this.#announce(problem);
  }

  /** Show the game as it is now. */
  show(shown: Shown): void {
    const { view } = shown;
    find("reconnecting", HTMLElement).hidden = !shown.lost;
    if (view) this.#draw(view, shown);
    else this.#show("loading");
    const news = this.#announcer.next(view, shown.lost, shown.message);
    if (news) this.#announce(news);
  }

  #show(screen: Screen): void {
    for (const each of SCREENS) {
      const element = find(each, HTMLElement);
      if (each === screen && element.hidden) window.scrollTo(0, 0);
      element.hidden = each !== screen;
    }
  }

  #title(text: string): void {
    const title = `${text} | brainpint`;
    if (document.title !== title) document.title = title;
  }

  #announce(text: string): void {
    const announcer = find("announcer", HTMLElement);
    // Emptied first, or saying the same thing twice would be silent.
    announcer.textContent = "";
    setTimeout(() => (announcer.textContent = text), 100);
  }

  #draw(view: PlayerView, shown: Shown): void {
    find("player", HTMLElement).hidden = false;
    say("player", `${view.nickname} · ${points(view.score)}`);
    switch (view.phase) {
      case "lobby":
        say("lobby-name", view.nickname);
        this.#title("You're in");
        this.#show("lobby");
        break;
      case "round_intro":
        this.#drawIntro(view);
        break;
      case "question_open":
      case "question_closed":
        this.#drawQuestion(view, shown);
        break;
      case "finished":
      case "cancelled":
        this.#drawEnd(view);
    }
  }

  #drawIntro({ round }: PlayerView): void {
    if (!round) return;
    const questions = `${round.questions} question${round.questions === 1 ? "" : "s"}`;
    say("intro-round", `Round ${round.number} of ${round.count}`);
    say("intro-title", round.title);
    say("intro-about", round.category ? `${round.category} · ${questions}` : questions);
    this.#title(`Round ${round.number}`);
    this.#show("intro");
  }

  #drawQuestion(view: PlayerView, shown: Shown): void {
    const { question } = view;
    if (!question) return;
    const open = view.phase === "question_open";
    say("question-number", `Question ${question.number} of ${question.count}`);
    say("prompt", question.prompt);
    find("prompt", HTMLElement).classList.toggle("long", question.prompt.length > 120);
    this.#options.forEach((button, place) => button.show(question.options[place], shown));

    const timer = find("timer", HTMLElement);
    timer.hidden = !open || shown.seconds === null;
    timer.classList.toggle("urgent", (shown.seconds ?? URGENT + 1) <= URGENT);
    say("seconds", String(shown.seconds ?? ""));

    let outcome = shown.message;
    if (!open) outcome = verdict(view);
    else if (!outcome && !shown.canAnswer) outcome = "Time's up!";
    say("outcome", outcome);
    find("outcome", HTMLElement).classList.toggle("good", !open && view.correct === true);
    say("standing", open ? "" : standing(view));
    this.#title(`Question ${question.number}`);
    this.#show("question");
  }

  #drawEnd(view: PlayerView): void {
    const finished = view.phase === "finished";
    say("over-title", finished ? `You came ${ordinal(view.rank)}!` : "The quiz ended early");
    say("over-score", points(view.score));
    this.#title(finished ? "Final results" : "The quiz ended early");
    this.#show("over");
  }
}
