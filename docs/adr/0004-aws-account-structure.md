# 0004: AWS accounts: an organisation with separate management and dev accounts

- **Status:** Accepted
- **Date:** 2026-12-02
- **Task:** BP-004

## Context

brainpint needs an AWS home for the dev stack now and a prod stack from
Epic 6. The bill must stay under £5 a month at idle, nobody should work
day to day as the root user, and the CLI should use short-lived
credentials rather than access keys stored on the laptop. Everything
here is also DVA-C03 material (IAM, STS, Organizations, Budgets).

## Options

1. **One account, dev and prod as separate stacks.** Simplest. But a
   mistake in dev can touch prod, the root user is the account people
   build in, and costs are mixed together.
2. **An organisation: a management account that only holds billing and
   identity, plus member accounts for dev (now) and prod (Epic 6).**
   A little more set-up; each account is a hard boundary for
   permissions, quotas and cost.
3. **A full landing zone (Control Tower).** Built for many teams; it
   adds Config, CloudTrail and other resources that cost money even at
   idle.

## Decision

Option 2. AWS Organizations and IAM Identity Center are free.

- **Management account:** the existing account. Consolidated billing,
  the budget, Identity Center. Nothing of brainpint is deployed here.
- **brainpint-dev:** where the CDK dev stack and course exercises go.
- **brainpint-prod:** created in Epic 6, when the prod stack first
  deploys.
- **Region:** eu-west-2 (London) for everything, except what AWS
  forces into us-east-1 (billing metrics, CloudFront certificates).
- **People:** one Identity Center user in an `Admins` group with the
  `AdministratorAccess` permission set on both accounts. The CLI signs
  in with `aws sso login`; there are no IAM users or access keys.

## Consequences

- Dev can be torn down, or the whole account closed, without risk to
  prod or billing.
- Budgets in the management account see the whole organisation's spend
  through consolidated billing.
- Each member account needs its own email address (plus addressing
  works) and its own `cdk bootstrap`.
- `AdministratorAccess` everywhere is broad; tighter permission sets are
  part of the security work in Epic 7.
- **Cost:** £0. Organizations, Identity Center, Budgets (the first two
  budgets) and Cost Anomaly Detection are free.
- **Revisit when:** someone else joins the project, or the account plan
  rules out Organizations (see `docs/aws-setup.md`).
