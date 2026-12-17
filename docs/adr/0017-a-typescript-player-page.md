# 0017: The player page is TypeScript, served by the game API

- **Status:** Accepted
- **Date:** 2026-12-17
- **Tasks:** BP-035, BP-036

## Context

Players open a page on their own phones, on a pub's patchy Wi-Fi. It has
to count down smoothly, keep their place through a lock or a refresh,
and work with a screen reader. BP-035 planned HTMX for it, with a little
TypeScript for the countdown and buttons.

## Options

1. **HTMX, with HTML from the game API.** Like the big screen. But each
   poll would replace the buttons, which moves a screen reader's place
   and can lose a tap. The token, the countdown and sending answers
   again would still need TypeScript, sharing the page with HTMX.
2. **TypeScript draws everything.** The game API already sends all a
   phone needs as JSON. No framework is needed for six screens.

## Decision

Option 2. The page is about 11 KB of JavaScript, with no framework.

**Nothing is taken away and made again.** Every screen is in the HTML
from the start. The script shows one at a time and changes the words.
The same four buttons serve every question, so focus stays put.

**The game API serves the page,** at `/join` and `/join/<code>`. Phones
use one address for everything, so there is no CORS to set up, and they
never reach the hosts' pages. `PLAYER_URL` tells Django what to put in
the QR code.

**The token is in `localStorage`.** It has to survive a closed tab. Any
script on the page could read it there, so a strict content security
policy allows only our own files to run, and only our own API to be
called. The worst a stolen token can do is answer for one player in one
game, for a day.

**Joining is safe to repeat.** The phone makes a random key and keeps it
until joining works. The player's ID is a hash of the game and the key,
so a second try finds the same player. This settles what ADR 0014 left
open.

**The countdown follows the server's clock.** Each answer carries the
server's time. The phone takes it to be halfway through the request, and
keeps the estimate from the quickest one. It can be wrong by no more
than half that trip.

**Each change is announced once.** A view's version also goes up when
somebody else answers, so the page goes by the phase, round and question
instead. The version is used to ignore an old view that arrives late.

**The look is shared.** esbuild reads the platform's `tokens.css` and
fonts, so there is one copy of each. Every built file has a name that
changes with its contents, so phones keep them for ever and ask only for
the small page.

**Three development tools:** TypeScript, esbuild and Node's types. The
tests use Node's own test runner. Nothing from npm reaches a phone.

## Consequences

- Types in `types.ts` copy the API's by hand. A Python test checks the
  example that the TypeScript tests start from, so a changed field is
  noticed.
- The code that touches the page has no automatic tests. It is kept thin
  and was checked by playing. A browser test could be added later.
- A phone polls every second in play, and every two in the lobby. A page
  nobody can see doesn't poll.
- If a phone's very first answers are all slow, the countdown can be
  over a second out until a quicker one comes. The server still decides
  what is too late.
- On AWS the built files can move to S3 and CloudFront, under the same
  address as the API.
- **Cost:** none locally. On AWS, 30 phones in a half-hour game make
  about 54,000 requests, so Lambda's free million covers about 18
  games a month. This is the main reason to add WebSockets.
- **Revisit when:** WebSockets arrive. `game.ts` then gets its news from
  a socket, and the rest stays as it is.
