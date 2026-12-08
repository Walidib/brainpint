# 0008: The quiz builder: rounds of picked questions, server-rendered HTMX partials

- **Status:** Accepted
- **Date:** 2026-12-08
- **Task:** BP-012

## Context

Hosts build a quiz in the browser as a set of rounds, each with one
category or a mixed bag, from questions they may use
(`Question.objects.usable_by`, ADR 0007). CLAUDE.md fixes Django
templates and HTMX for the platform. The quiz is a plan, not a game:
BP-030 freezes a copy into the game snapshot when a game starts, so
later edits never reach a running game. Writing questions in the
browser is a separate task (BP-014), so the builder only picks.

## Options

1. **A single-page builder in JavaScript** talking to a JSON API.
   Smooth, but a second front end to build, test and secure.
2. **Plain Django forms**, one page load per change. Simple, but every
   tick or move reloads a long page.
3. **HTMX swapping server-rendered parts of the page.** Each change
   posts a normal form; the view answers an HTMX request with just the
   changed part (a round, the rounds list, the settings) and anything
   else with a redirect to the builder. One set of templates, and the
   page still works with JavaScript off.

For HTMX itself: a CDN link (nothing to store, but a third party on
every page and a supply-chain risk), or a pinned copy in the repo.

For filling rounds: picking each question, or picking plus "fill at
random" up to a number.

## Decision

Option 3, with HTMX 2.0.11 vendored at
`static/vendor/htmx-2.0.11.min.js`, its SHA-256 checked against
jsDelivr's published hash and noted in `static/vendor/README.md`.
Pre-commit hooks skip vendored files so they stay byte-for-byte.
The CSRF token goes in an `hx-headers` attribute on `<body>`.

The model is `Quiz` (owned by an organisation, 10 to 120 seconds per
question), `Round` (position, optional title, optional category) and
`RoundQuestion` (position in the round). The rules live in
`quizzes/picking.py`, apart from the views:

- a question may appear only once in a quiz;
- a round with a category takes only that category's questions;
  changing the category removes the ones that no longer fit;
- at most 10 rounds of at most 20 questions, and at least one round;
- every add re-checks `usable_by`, so a forged form can't add a draft
  or another organisation's question.

Positions are unique per round (and per quiz) and checked at commit,
so swaps and renumbering don't trip over themselves. Another
organisation's quiz answers 404, not 403, so its existence isn't
revealed.

## Consequences

- One set of templates serves HTMX and no-JavaScript visitors;
  tests cover both answers for every change.
- Views must re-render exactly what the template swaps out, with the
  same context; a helper (`round_context`) builds it in one place,
  after two bugs where a redrawn round missed some of it.
- The builder page runs the same number of queries however many
  rounds and questions it has, and a test holds it there.
- Upgrading HTMX is a deliberate change: download, check the hash,
  rename the file.
- After a move or removal, keyboard focus goes back to the top of the
  page; fixing that belongs with the accessibility work (Epic 11).
- **Cost:** none; HTMX is served with the other static files.
- **Revisit when:** the builder needs live collaboration between
  hosts, or drag and drop that HTMX can't express simply.
