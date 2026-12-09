# 0009: Curated packs from an Open Trivia Database snapshot in the repo

- **Status:** Accepted
- **Date:** 2026-12-09
- **Task:** BP-013

## Context

Every host needs questions from day one, before anyone writes their
own (BP-014) or generates them (BP-090). The source must be openly
licensed for a site that may take payments (the Stripe test-mode game
pass), the licence must be credited on the site, and running the
import twice must add nothing.

## Options

Sources:

1. **The Trivia API.** About 14,600 questions with stable IDs, but
   CC BY-NC 4.0: commercial use needs a paid subscription.
2. **OpenTriviaQA.** CC BY-SA 4.0, but an old dump with up to five
   answers per question (we allow four) and no IDs.
3. **Open Trivia Database (OpenTDB).** CC BY-SA 4.0, about 5,300
   checked questions, multiple choice with four answers or true or
   false, and categories that match ours. No question IDs, and one API
   call every 5 seconds.

Where the seed command reads from:

1. **The API, on every run.** Nothing stored, but minutes per run,
   different results each time, and every deploy depends on a free
   third-party site.
2. **A snapshot in the repo.** One command downloads it on purpose; the
   seed command reads the files, offline and the same every time.

## Decision

OpenTDB, through a snapshot: `manage.py fetch_opentdb` downloads six
categories (1,187 questions on 2026-12-09) into
`questions/data/opentdb/*.json`, one file per category, each well under
the 500 KB pre-commit limit, with a README carrying the attribution.
`manage.py seed_curated_packs` imports them into four curated packs:
Sports, Music and Film directly, and Culture from Art, Books, and
Musicals & Theatres.

A question's identity is `external_id`: "opentdb:" and a SHA-256 hash
of OpenTDB's text, unique when set (a partial unique index). Editing a
question here leaves it alone, so a corrected question isn't imported
again. Imported questions are published at once, since OpenTDB checks
submissions first; one that can't pass `Question.problems()` or our
field lengths is skipped and counted by reason. The import is one
transaction.

Each pack records its source and licence (a CHECK constraint makes the
licence required when there is a source), and a public `/credits/`
page, linked from every page's footer, lists them.

## Consequences

- Seeding a fresh database (locally, in tests, on AWS) needs no
  network and takes under a second.
- The snapshot is under CC BY-SA 4.0, not the repo's licence; the
  README says so. Questions we change stay under CC BY-SA 4.0.
- Refreshing is deliberate: run the fetch command, review the diff,
  commit. A refresh can't add a duplicate, but a question OpenTDB
  rewrites comes in as a new one.
- Answers are mixed in an order taken from the question's ID, so it is
  the same on every run and the right answer is spread evenly across
  positions.
- **Cost:** none.
- **Revisit when:** a source with stable IDs and a fitting licence
  appears, or we need categories OpenTDB doesn't cover (BP-133).
