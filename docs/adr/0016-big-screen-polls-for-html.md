# 0016: The big screen polls for ready-made HTML

- **Status:** Accepted
- **Date:** 2026-12-17
- **Task:** BP-034

## Context

The big screen has to follow a game from the lobby to the podium with
nobody touching it. ADR 0003 chose polling over WebSockets for the MVP.
What was left to decide is who turns a game into a screen, how the
countdown runs, and where the leaderboard fits in.

## Options

1. **The browser draws it.** JavaScript asks the game API for JSON and
   builds each screen. The host would need a token for the game API, and
   the screens would be written in a second language.
2. **Django draws it, and HTMX swaps it in.** The host is already signed
   in to Django, and templates are already how we write pages.

## Decision

Option 2. One page stays open, and asks Django once a second for what to
show now.

**It says what it is already showing.** Each screen has a key made of
the game's version, the stage and the seconds left. If nothing would
look different, the answer is an empty 204 and the page is left alone.

**Trouble never reaches the room.** If Redis is down, the last screen
stays up and the page keeps asking. If the host's sign-in or the game
has run out, the page loads again, which shows the right thing.

**The countdown comes from the server,** with each poll. There is no
JavaScript to write, and the laptop's clock can be wrong.

**The leaderboard shows after each round,** for 8 seconds, once the last
answer has shown for its own 8. It isn't a new phase of the game. The
question stays closed for longer, and the core says when the screens
should switch (`leaderboard_at`). The last round goes straight to the
podium.

**Plain CSS, with the design in `tokens.css`.** It holds the colours,
sizes and fonts from Figma, for the phone view (BP-035) to share. The
fonts are in the repository, so no visitor's browser contacts a font
service.

## Consequences

- A change takes up to a second to show, and now and then the countdown
  skips a number. BP-036 gives phones a smooth one.
- Each open screen costs one request a second, with four small database
  queries (the session, host, organisation and game) and one read from
  Redis. That is little, as there is one screen for each game.
- The screen is drawn for 16:9 and scales to any size. On a phone it
  becomes one column.
- A round's last question stays closed for 16 seconds. Phones show the
  player's own result for all of it.
- **Cost:** none locally. On AWS each poll is a Lambda call, about 1,800
  for a half-hour game, which the free tier covers many times over.
- **Revisit when:** WebSockets arrive. The same template can then be
  sent when the game changes, and the key still says what is new.
