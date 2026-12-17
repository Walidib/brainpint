# Decision records

One short record per significant decision, especially anything that
affects cost. Copy [template.md](template.md) to the next number
(`0017-short-title.md`), fill it in, and keep it to a page.

A record is never edited to change its decision: write a new one and
mark the old one "Superseded by NNNN".

| No. | Decision | Status |
|---|---|---|
| [0001](0001-django-and-fastapi-split.md) | Django for the platform, FastAPI for the game | Accepted; who signs player tokens superseded by 0014 |
| [0002](0002-ports-and-adapters.md) | Ports and adapters around the game core | Accepted |
| [0003](0003-polling-before-websockets.md) | Polling before WebSockets | Accepted |
| [0004](0004-aws-account-structure.md) | AWS accounts: an organisation with separate management and dev accounts | Accepted |
| [0005](0005-host-accounts-email-user-private-by-default.md) | Host accounts: an email-only user model, private by default | Accepted; organisation link superseded by 0006 |
| [0006](0006-hosts-join-organisations-through-memberships.md) | Hosts join organisations through memberships | Accepted |
| [0007](0007-question-workflow-per-question.md) | The question bank: a workflow per question, curated packs without an owner | Accepted |
| [0008](0008-quiz-builder-htmx-partials.md) | The quiz builder: rounds of picked questions, server-rendered HTMX partials | Accepted |
| [0009](0009-curated-packs-from-an-opentdb-snapshot.md) | Curated packs from an Open Trivia Database snapshot in the repo | Accepted |
| [0010](0010-hosts-publish-their-own-questions.md) | Hosts publish their own questions | Accepted |
| [0011](0011-three-seconds-to-change-an-answer.md) | Three seconds to change an answer before a question closes early | Accepted |
| [0012](0012-ports-and-the-game-service.md) | The ports, and one service that plays stored games | Accepted; where adapters live superseded by 0013 |
| [0013](0013-games-in-redis-opened-by-django.md) | Games live in Redis, and Django opens them | Accepted |
| [0014](0014-player-tokens-and-the-game-api.md) | Player tokens, and how phones talk to the game API | Accepted |
| [0015](0015-game-alarms-in-redis.md) | Game timers are alarms in Redis, watched by a worker | Accepted |
| [0016](0016-big-screen-polls-for-html.md) | The big screen polls for ready-made HTML | Accepted |
| [0017](0017-a-typescript-player-page.md) | The player page is TypeScript, served by the game API | Accepted |
| [0018](0018-results-saved-by-a-worker.md) | A worker saves each game's results; nicknames go after 90 days | Accepted |
