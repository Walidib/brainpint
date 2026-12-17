/** Starts the page: carry on with a game, or ask to join one. */

import { api } from "./api.ts";
import { Game } from "./game.ts";
import { type Form, Page } from "./page.ts";
import { codeInAddress, Memory, tidyCode } from "./session.ts";

const memory = new Memory(() => localStorage);
let game: Game | null = null;
let joining = false;

const page = new Page({
  join: (form) => void join(form),
  choose: (optionId) => game?.choose(optionId),
  again: () => {
    leave();
    history.replaceState(null, "", "/join");
    page.askToJoin("");
  },
});

function leave(): void {
  game?.stop();
  game = null;
  memory.leave();
}

/** Follow a game with a token we have. */
function play(token: string, returning: boolean): Game {
  let heard = !returning;
  game = new Game(api, token, {
    changed: (shown) => {
      heard ||= shown.view !== null;
      page.show(shown);
    },
    gone: (message) => {
      leave();
      // A token left over from another day is nobody's problem.
      page.askToJoin(codeInAddress(location.pathname), heard ? message : "");
    },
  });
  return game;
}

async function join({ code, nickname, extraTime }: Form): Promise<void> {
  if (joining) return;
  const tidy = tidyCode(code);
  if (!tidy) return page.explain("Type the code from the big screen.", "code");
  if (!nickname.trim()) return page.explain("Choose a nickname.", "nickname");

  joining = true;
  page.explain("");
  page.joining(true);
  const reply = await api.join({
    code: tidy,
    nickname,
    join_key: memory.joinKey(),
    extra_time: extraTime,
  });
  joining = false;
  page.joining(false);

  if (reply.kind === "ok") {
    memory.joined({ code: tidy, token: reply.body.token });
    // Refreshing, or sharing the page, then leads to the same game.
    history.replaceState(null, "", `/join/${tidy}`);
    play(reply.body.token, false).start(reply);
  } else if (reply.kind === "lost") {
    page.explain("We can't reach the game just now. Try again.");
  } else if (reply.reason.startsWith("nickname")) {
    page.explain(reply.message, "nickname");
  } else {
    page.explain(reply.message, reply.reason === "game_not_found" ? "code" : undefined);
  }
}

// A locked phone stops the page. Catch up as soon as it is back.
document.addEventListener("visibilitychange", () => {
  if (document.hidden) game?.pause();
  else game?.resume();
});
window.addEventListener("online", () => game?.resume());

const code = codeInAddress(location.pathname);
const session = memory.session();
if (session && (!code || code === session.code)) play(session.token, true).start();
else page.askToJoin(code);
