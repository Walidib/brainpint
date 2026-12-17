# 0014: Player tokens, and how phones talk to the game API

- **Status:** Accepted
- **Date:** 2026-12-17
- **Tasks:** BP-031, BP-032

## Context

Players have no account, only a nickname. A phone must be able to prove
which player it is after a lock, a refresh or a lost signal, and nobody
may answer as somebody else. The game API also has to cope with a whole
room answering at once, and with people guessing game codes.

## Decision

**A signed token, made by the game API.** Joining returns a JSON Web
Token holding the game's ID, a random player ID, what the token is for
and when it ends. Nothing is stored for it, so checking one needs no
lookup. ADR 0001 expected the platform's secret to sign tokens, but the
game API both makes and checks them, so it has its own secret,
`PLAYER_TOKEN_SECRET`, and Django never sees it. We use PyJWT rather
than our own format, as signing is easy to get subtly wrong.

**Tokens last 24 hours.** Nobody knows when a game will end. Once it
has, the rules refuse answers, and a day later the game is gone.

**The token travels in the `Authorization` header,** not a cookie. Other
sites can't make a browser send it, so it needs no CSRF protection.
BP-035 decides where the phone keeps it.

**Three endpoints.** `POST /api/join`, `GET /api/state` and
`PUT /api/answer`. Each returns the player's view, so a phone needn't
ask again after acting. Every error has a `reason` for code and a
`message` for people. The code is sent in the body, not the address, so
it stays out of logs.

**The server's time is the only time.** An answer is timed when it
arrives. Views include the server's time, so a phone whose clock is
wrong still counts down correctly.

**Wrong codes are limited, joins are not.** An address may try 30 codes
that don't exist in a minute. Everyone in a pub shares one address, so
a limit on joins would turn players away.

**Changes to one game take turns.** In a test, 100 answers at once made
10 fail: everyone loaded the same version, one save won, and the rest
tried again until they ran out of attempts. Now each copy of the game
API changes a game once at a time. The version check (ADR 0012) still
settles clashes between copies.

## Consequences

- A token can't be cancelled before it ends. Removing a player (after
  the MVP) works anyway, as someone who isn't in the game is refused.
- Changing the secret signs out every player.
- If the reply to a join is lost, trying again says the nickname is
  taken. BP-035 should send a key that makes joining safe to repeat.
- Someone guessing codes on a pub's Wi-Fi can stop others there joining
  for up to a minute.
- Addresses are kept in Redis for a minute. The access log is off, as it
  would keep them for longer.
- Behind a proxy every phone appears to have the proxy's address. The
  Helm chart (BP-040) and AWS must pass on the real one, or everyone
  shares one limit.
- On AWS each Lambda handles one request at a time, so turns don't help
  there. BP-063 must test a full room on DynamoDB.
- **Cost:** none. No storage or calls are needed to check a token.
- **Revisit when:** players can have accounts (Epic 12).
