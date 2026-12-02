# AWS set-up

How brainpint's AWS accounts were set up (BP-004, decision in
[ADR 0004](adr/0004-aws-account-structure.md)). Most steps happen in the
AWS console, signed in as the root user, and only once. Console labels
change from time to time; the order of the steps is what matters.

Never commit account IDs, email addresses, start URLs or anything from
`~/.aws/` to this repository.

## 0. Before you start

- An AWS account you can sign in to as root. This becomes the
  **management account**.
- Check its plan under *Billing and Cost Management → Account plan*.
  Accounts opened since mid-2025 may be on the **Free plan**, which
  limits some services, including Organizations. Upgrading to the
  **Paid plan** keeps any remaining credits; the budget in step 2 is
  what protects you from surprise charges.
- An authenticator app or a passkey for MFA.

## 1. Lock down the root user

1. Sign in as root → account menu → *Security credentials*.
2. *Assign MFA device*: a passkey or an authenticator app. Add a second
   device if you can, so losing a phone doesn't lock you out.
3. Under *Access keys*: there should be none. Delete any you find.
4. *Account* page → *IAM user and role access to Billing information* →
   activate it, so the Identity Center admin can see billing later.

## 2. Budget and alarms (before anything else costs money)

In *Billing and Cost Management*:

1. *Budgets → Create budget → Use a template → Zero spend budget*,
   with your email as the recipient. It emails as soon as anything
   costs more than $0.01.
2. *Create budget → Customize → Cost budget*, monthly, fixed amount
   **$6** (roughly £5; Budgets work in USD). Alerts:
   - actual cost above 50%;
   - actual cost above 80%;
   - forecasted cost above 100%.
3. *Cost Anomaly Detection*: check that the default services monitor
   exists and has an email subscription (daily summary is fine).
4. *Billing preferences*: turn on *Free Tier usage alerts* by email.

## 3. Organisation and the dev account

1. *AWS Organizations → Create an organization* (all features).
2. *Add an AWS account → Create an AWS account*:
   - name `brainpint-dev`;
   - email: a new address you control. Plus addressing works, for
     example `you+brainpint-dev@yourdomain`.
   - leave the IAM role name as `OrganizationAccountAccessRole`.
3. Optional, for later: *IAM → Root access management* can remove the
   root password from member accounts entirely.

`brainpint-prod` is created the same way in Epic 6.

## 4. IAM Identity Center

1. Switch the console region to **Europe (London) eu-west-2**.
2. *IAM Identity Center → Enable* (organisation instance).
3. *Groups → Create group* `Admins`.
4. *Users → Add user*: your own name and email, added to `Admins`.
   Accept the invitation email, set a password and register MFA.
5. *Permission sets → Create* → predefined `AdministratorAccess`,
   session duration 8 hours.
6. *AWS accounts* → select the management account and `brainpint-dev`
   → *Assign users or groups* → `Admins` with `AdministratorAccess`.
7. Note the **AWS access portal URL** from the *Settings summary*. You
   need it once, for the CLI below.

## 5. AWS CLI with SSO

```bash
brew install awscli
```

```bash
aws configure sso
```

Answer the prompts:

| Prompt | Answer |
|---|---|
| SSO session name | `brainpint` |
| SSO start URL | the access portal URL from step 4 |
| SSO region | `eu-west-2` |
| SSO registration scopes | press Enter (default) |
| Account | `brainpint-dev` |
| Role | `AdministratorAccess` |
| CLI default client Region | `eu-west-2` |
| CLI default output format | `json` |
| Profile name | `brainpint-dev` |

Run `aws configure sso` once more for the management account, with the
profile name `brainpint-management`. Both profiles share the `brainpint`
session, so one `aws sso login --sso-session brainpint` signs in both
for 8 hours.

The result in `~/.aws/config` looks like this (placeholders shown):

```ini
[sso-session brainpint]
sso_start_url = https://d-xxxxxxxxxx.awsapps.com/start
sso_region = eu-west-2
sso_registration_scopes = sso:account:access

[profile brainpint-dev]
sso_session = brainpint
sso_account_id = 111111111111
sso_role_name = AdministratorAccess
region = eu-west-2
output = json

[profile brainpint-management]
sso_session = brainpint
sso_account_id = 222222222222
sso_role_name = AdministratorAccess
region = eu-west-2
output = json
```

## 6. Check it worked

```bash
aws sso login --sso-session brainpint
```

```bash
aws sts get-caller-identity --profile brainpint-dev
```

The ARN should contain `AWSReservedSSO_AdministratorAccess` and the dev
account's ID.

```bash
aws iam get-account-summary --profile brainpint-management --query SummaryMap.AccountMFAEnabled
```

`1` means the management account's root user has MFA.

```bash
aws budgets describe-budgets --profile brainpint-management --account-id "$(aws sts get-caller-identity --profile brainpint-management --query Account --output text)" --query 'Budgets[].[BudgetName,BudgetLimit.Amount]' --output table
```

Both budgets from step 2 should be listed.

## Day to day

- `export AWS_PROFILE=brainpint-dev` in the shell you deploy from, then
  `aws sso login --sso-session brainpint` when the session expires.
- Never create IAM users or access keys for yourself.
- `cdk bootstrap` for the dev account comes in Epic 5.
