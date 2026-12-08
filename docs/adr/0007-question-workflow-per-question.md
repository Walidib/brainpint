# 0007: The question bank: a workflow per question, curated packs without an owner

- **Status:** Accepted
- **Date:** 2026-12-08
- **Task:** BP-011

## Context

Questions need a draft → review → published workflow, and only
published questions may be used in a quiz. Later work leans on it:
AI-generated packs land as drafts (BP-090), players report a single
wrong question (BP-132), and curated packs are shared by every host
(BP-013) while a host's own questions stay with their organisation.
The game core's snapshot (`docs/game-core.md`) wants each question as
a prompt, two to four options and one correct option.

## Options

1. **Status on the pack; questions follow it.** One status to manage,
   but one reported question means unpublishing the whole pack.
2. **Status on each question; the pack only groups them.** One bad
   question goes back to review alone; more rows to act on, which
   admin actions on many questions at once make easy.
3. **Options as a JSON list on the question.** One table fewer, but
   PostgreSQL can't check it and the admin needs a custom editor.
4. **Options as rows.** The database can check positions and "at most
   one correct"; the admin edits them as an inline table.

For ownership, curated packs could belong to a special "brainpint"
organisation, or to none (a nullable foreign key).

## Decision

Options 2 and 4. Each `Question` has its own status, changed only by
`submit_for_review()`, `publish()` and `return_to_draft()`, never by
editing the field; publishing needs the `questions.publish_question`
permission. `Question.objects.usable_by(organisation)` is the one
definition of "may be used in a quiz": published, in a curated pack or
the organisation's own. Every question is in exactly one pack, and a
pack with no organisation is curated.

The database holds what it can: CHECK constraints on kind, source,
status, seconds (10 to 120) and "published exactly when it has a
publication date"; option positions 1 to 4, unique per question and
checked at commit so rows can swap; and a partial unique index for at
most one correct option. Rules over several rows (two to four options,
exactly one correct, True and False) are in `Question.problems()`,
checked before review and before publishing.

## Consequences

- A reported or wrong question is returned to draft on its own; games
  already started keep their frozen copy.
- Questions in review or published are read-only in the admin, so a
  change always goes back through review.
- Status changes are one guarded `UPDATE ... WHERE status IN (...)`,
  so two reviewers acting at once can't both succeed.
- The "one correct option" index can't be deferred to the commit, so
  code that moves the tick must clear the old one first; the admin
  saves options in that order, and a test fails without it.
- A curated pack has no organisation, so every query about packs must
  treat "none" as "everyone's"; `usable_by` and the admin's owner
  filter do.
- **Cost:** none.
- **Revisit when:** packs need publishing as a unit (for example a
  marketplace, BP-163), or questions are shared between packs.
