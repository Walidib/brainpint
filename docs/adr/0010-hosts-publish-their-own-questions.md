# 0010: Hosts publish their own questions

- **Status:** Accepted
- **Date:** 2026-12-09
- **Task:** BP-014

## Context

Hosts need to write questions in the browser, in their organisation's
packs, and use them in quizzes. ADR 0007 gave every question a draft →
review → published workflow, with publishing limited to staff who hold
`questions.publish_question`. That suits curated questions, which
every host sees. A host's questions are only ever seen by their own
organisation's hosts (`usable_by`), and in the MVP most organisations
are one person, the owner.

## Options

1. **The host publishes, once the question is complete.** No waiting;
   a mistake only reaches the organisation that made it.
2. **The organisation's owner publishes.** A review queue page;
   in a one-person organisation it behaves like option 1.
3. **brainpint staff publish.** Slow for hosts, and work for staff, for
   questions nobody outside the organisation sees.

For editing a published question: send it back to draft first (as the
admin does), or edit it in place and check it again on saving.

## Decision

Option 1, with edits in place. "Save and publish" saves the question,
then moves it draft → review → published at once through the model's
guarded moves (`submit_for_review()`, `publish()`), so the host path and
the admin path share one definition of complete (`Question.problems()`)
and one way of changing status. A question that isn't complete is kept
as a draft, and its page lists what is missing.

Saving a published question re-runs `problems()` in the same
transaction as the save; if anything is wrong, the transaction is
rolled back and the published version stays as it was.

Hosts make their own packs. Every pack and question page is limited to
the host's organisation, and curated packs answer 404, so hosts can use
curated questions but not change them. Deleting a question asks first,
says how many quizzes use it, and renumbers the rounds it leaves.

## Consequences

- No review queue to build or staff; host questions are usable
  straight away.
- The admin keeps ADR 0007's rules for staff (read-only unless a
  draft), so the two paths differ in who may publish, not in what a
  publishable question is.
- A fix to a published question shows up at once in every quiz that
  uses it; games already started keep their own copy.
- `questions` views now use `quizzes.models.Round` (to renumber rounds
  after a delete); the models still depend one way only, quizzes on
  questions.
- **Cost:** none.
- **Revisit when:** organisations have several hosts who want sign-off
  (option 2), or host questions are shared beyond their organisation
  (for example a marketplace, BP-163), which would need option 3.
