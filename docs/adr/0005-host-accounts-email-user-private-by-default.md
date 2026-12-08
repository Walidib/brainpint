# 0005: Host accounts: an email-only user model, private by default

- **Status:** Accepted; the link from host to organisation is superseded
  by [0006](0006-hosts-join-organisations-through-memberships.md)
- **Date:** 2026-12-04
- **Task:** BP-010

## Context

Hosts need accounts; players never do. The user model has to be chosen
before the first real migration, because Django's own tables (admin
log, permissions) point at it and swapping it later means rewriting
those links by hand. CLAUDE.md asks for as little personal data as
possible, and on AWS hosts will sign in through Cognito (BP-070), which
identifies people by email. Separately, the platform will grow dozens
of private pages (quizzes, packs, game history, billing), and a
forgotten `@login_required` would quietly make one public.

## Options

For the user model:

1. **Django's built-in `User`.** No code. But it signs in by username,
   stores first and last names, and cannot be swapped later.
2. **`AbstractUser` with email as the sign-in field.** Little code, but
   still carries a username column and names we don't want.
3. **`AbstractBaseUser` + `PermissionsMixin`.** We declare only email,
   `is_active`, `is_staff` and `date_joined`, and write a small manager.
   A little more code; the table holds only what we need.

For protecting pages:

1. **`@login_required` on each private view.** Django's classic way. A
   forgotten decorator makes a private page public.
2. **`LoginRequiredMiddleware` (Django 5.1+), with
   `@login_not_required` on each public view.** A forgotten decorator
   makes a public page ask for sign-in, which is noticed at once and
   leaks nothing.

## Decision

A custom `accounts.User` built on `AbstractBaseUser` and
`PermissionsMixin`, signing in by email, with email unique without
regard to case (a unique index on `LOWER(email)`) and looked up without
regard to case at sign-in. Each host belongs to one `Organisation` and
any number of its `Venue`s.

Every page is private by default through `LoginRequiredMiddleware`.
Public views are marked `@login_not_required` and listed in
`PUBLIC_VIEWS` in `services/platform/tests/test_accounts_views.py`; a
test fails if the marked views and that list differ.

## Consequences

- No username or names are stored, so there is less personal data to
  protect, export or erase.
- Email as the identity matches Cognito; BP-070 can link a Cognito user
  to this record by email (or its `sub`) without changing the model.
- Making a page public takes two deliberate edits, one of them in a
  test a reviewer will see.
- Every public view must remember `@login_not_required`, including the
  health check (probes never sign in) and, later, the player pages if
  any are served by Django (BP-034, BP-035).
- We maintain a small `UserManager` and our own admin class for users
  (`accounts/admin.py`), since Django's `UserAdmin` expects the fields
  we left out.
- Local databases created before BP-010 had to be reset once.
- **Cost:** none.
- **Revisit when:** hosts need a display name (add one field, optional),
  or Cognito replaces Django auth everywhere and the local user record
  becomes a thin link to Cognito.
