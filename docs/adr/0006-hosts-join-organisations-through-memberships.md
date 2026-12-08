# 0006: Hosts join organisations through memberships

- **Status:** Accepted
- **Date:** 2026-12-08
- **Task:** BP-010

## Context

ADR 0005 linked each host to one organisation with a foreign key. Two
real cases strain that. Freelance quizmasters often run quizzes for
several pubs, so one person may belong to several organisations.
Billing (Epic 8) needs to know who may pay and invite others, which a
plain link cannot say. And people who quiz with friends, not at a pub,
still need somewhere for their quizzes and games to live.

The tables hold no real data yet, so changing the link now costs one
migration; later it would mean moving live accounts.

## Options

1. **Keep the foreign key; add memberships later.** Nothing to do now.
   Later needs a data migration on live data, and there is no role in
   the meantime.
2. **A membership table now, limited to one organisation per host.**
   `Membership(user, organisation, role)` with a unique rule on the
   user. Same behaviour for the MVP, an owner role for billing, and
   freelancers later by dropping one constraint.
3. **A membership table now, several organisations allowed.** Needs an
   "organisation for this session" switcher on every page. That is the
   real work, and it is not MVP.
4. **Allow hosts with no organisation, for friends' games.** Every
   query for quizzes, games and billing would need a second path for
   hosts without one, which is where data leaks come from.

## Decision

Option 2. Hosts belong to organisations through `Membership`, with a
role of `owner` or `host`; whoever signs up is the owner. PostgreSQL
allows one membership per user for now
(`accounts_membership_one_org_per_user`). Code reads `user.organisation`,
a property over the one membership, so allowing several later changes
one place.

A group of friends signs up as a personal organisation of one (option
4 rejected). The sign-up form asks for "your pub, quiz or group name".

## Consequences

- Freelance quizmasters later: drop one constraint, and add a switcher
  that `user.organisation` reads from the session.
- Billing can ask "is this member an owner?" from the start.
- Every host has an organisation, so quizzes, games and billing always
  hang off one, with no second code path.
- Migration 0002 copied each existing host's organisation into an
  owner membership. Django generated it dropping the old column first,
  which would have lost the data; it was reordered by hand, and tests
  run it both ways.
- A game's venue must be optional (noted on BP-030): friends' games
  have none. A business or personal `kind` on `Organisation` for
  pricing is noted on BP-157.
- **Cost:** none.
- **Revisit when:** a freelance quizmaster needs a second organisation,
  or a role beyond owner and host is needed.
