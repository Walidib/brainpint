# Backlog

The work is split into epics, and each epic into tasks small enough for one branch and one pull request. Task IDs follow the `BP-xxx` commit prefix. Each task says what "done" means so it is clear when to close it. Each epic's *Target* is the end of the week it belongs to in the plan; it becomes the milestone's due date.

## Order of work

Epics follow the 9-week plan (30 Nov 2026 to 29 Jan 2027):

1. **Weeks 1-3, build locally:** foundations (Epic 0), question bank (Epic 1), game core (Epic 2), a playable game with polling (Epic 3).
2. **Week 4, local scale:** Kubernetes, Kafka and the first load test (Epic 4).
3. **Weeks 5-6, MVP on AWS:** infrastructure with CDK (Epic 5), then the MVP live and played with friends on 9-10 January (Epic 6).
4. **Week 7:** security and observability (Epic 7) and Stripe test-mode payments (Epic 8).
5. **Week 8, light build:** Bedrock, canaries and the README (Epic 9).
6. **Throughout:** DVA-C03 study (Epic 10), exam by Friday 29 January.
7. **After the MVP:** what makes brainpint stand out, in this order: accessibility good enough for blind and partially sighted players to play on their own (Epic 11), self-organised leagues that keep groups playing for a season (Epic 12), and choosing questions by source and category (Epic 13). Then organisers inviting players by email or SMS (Epic 14), and the extras (Epic 15), as time allows.

The MVP stays as it is, but it lays cheap groundwork for Epics 11-13 so they don't need a rewrite: the game core supports per-player extra time and host-paced games, questions carry a category and a source, rounds have a category, players have an opaque ID that an account can be linked to later, and the views use semantic HTML with screen-reader announcements from the start.

The MVP is the line: individual players, timers, multiple choice and true or false, polling, one paid plan. Anything else goes into Epic 15, not into the current week. If a week ends more than three days behind, cut in this order: BP-090 Bedrock, BP-091 canary releases, BP-070 Cognito (keep Django auth), BP-041 Kafka adapter. Keep the playable game, the AWS deployment and the exam.

## Epic 0: Foundations

*Target:* 2026-12-06

- [ ] **BP-001 Project setup.** The repository, tooling, local services, both service skeletons and CI, in one pull request. In detail:
  - **uv workspace:** a root `pyproject.toml` with `[tool.uv.workspace]` members `packages/game_core`, `services/platform`, `services/game_api` and `services/workers`, each with its own `pyproject.toml` and `src/` package. Pin the newest Python that AWS Lambda supports (check before choosing; probably 3.14), not the newest release. Commit `uv.lock`.
  - **Folder layout from the plan:** also create `frontend/player/`, `deploy/helm/`, `infra/cdk/`, `loadtests/` and `docs/adr/`, each with a one-line README saying what goes there.
  - **Code quality:** ruff for linting and formatting, `mypy --strict` across the workspace, pytest with one smoke test per package, and pre-commit hooks for ruff, ruff-format, mypy and gitleaks, plus the basic checks (trailing whitespace, end of file, YAML, large files).
  - **Docker Compose:** PostgreSQL and Redis with health checks and named volumes, plus both services. Add a `.env.example`; every setting comes from environment variables and no secrets go in the repo.
  - **Django skeleton** in `services/platform`: don't name the project package `platform`, because that shadows Python's standard library module (use, for example, `brainpint_platform`). Settings from environment variables, PostgreSQL through `DATABASE_URL`, and a `/healthz` endpoint that checks the database. Multi-stage Dockerfile running as a non-root user.
  - **FastAPI skeleton** in `services/game_api`: an app factory, typed settings with pydantic-settings, and a `/healthz` endpoint that checks Redis. Multi-stage Dockerfile running as a non-root user, served by uvicorn.
  - **Tests:** pytest-django against the real Compose PostgreSQL; the FastAPI tests use httpx. A health-check test for each service.
  - **GitHub Actions:** on every pull request and on pushes to `develop`, run `uv sync --frozen`, ruff check, ruff format check, mypy and pytest, with PostgreSQL and Redis service containers and uv caching.
  - **Pull request template** with a task-ID title and a checklist, as in Career Hub.
  *Done when:* `uv sync` and `pre-commit run --all-files` pass, `docker compose up` brings up both services with `/healthz` answering 200, and CI is green on a pull request.
- [ ] **BP-002 Game core design.** Written in `docs/game-core.md`: the game states (lobby, round intro, question open, question closed, finished, cancelled) and the moves between them; the inputs (start game, player joins, answer submitted, timer fires, host advances, host ends the game); the outputs (new state plus events such as `game.created`, `question.opened`, `answer.submitted`, `question.closed` and `game.finished`); pacing (timed, host-paced, mixed) and per-player extra time; rounds by category; and the rules that must always hold (for example, no answers count after a player's deadline, and scores never go down).
  *Done when:* the design is written down and agreed, with a state diagram and the list of events and their payloads.
- [ ] **BP-003 First decision records.** A short ADR template in `docs/adr/`, then three records: the Django and FastAPI split, ports and adapters around the game core, and polling before WebSockets.
  *Done when:* the template and the three ADRs are in `docs/adr/`.
- [ ] **BP-004 AWS account set-up.** Billing budget and alarm first, MFA on the root user, an admin user through IAM Identity Center, an AWS CLI profile that signs in with SSO, and a separate dev setup.
  *Done when:* the budget alarm exists, the root user has MFA, and `aws sts get-caller-identity` works through the SSO profile.
- [ ] **BP-005 Visual design in Figma.** A nice, playful look that is accessible from the start (WCAG 2.2 AA contrast, large touch targets, nothing that relies on colour alone): name and logo treatment, colours and type as tokens for light and dark mode, and the MVP screens: big screen (lobby with code and QR, round intro, question with countdown, answer reveal, leaderboard, final results) and phone (join, waiting, answering, your result). Includes the join screen's extra-time choice.
  *Done when:* the tokens and every MVP screen are in Figma, and their contrast has been checked.

## Epic 1: Question bank and quiz builder

*Target:* 2026-12-13

- [ ] **BP-010 Host accounts.** Host sign-up, sign-in and sign-out with Django auth. The data model goes organisation, then venues, then hosts, from the start, even though the MVP has one host per account.
  *Done when:* a host can sign up and sign in, and tests cover the private pages redirecting visitors.
- [ ] **BP-011 Question bank models.** Packs, questions (multiple choice and true or false), categories (sports, culture, music, film, and more later) and tags, with a draft, review and published workflow, and the Django admin set up properly (filters, search, workflow actions). Each question records its source (curated, host-written or AI-generated).
  *Done when:* questions can be written and published in the admin, and only published questions can be used in a quiz.
- [ ] **BP-012 Quiz builder.** HTMX pages to create a quiz from the question bank as a set of rounds, each with one category (or a mixed bag), picking questions or filling at random, and set the seconds per question. Writing your own questions is BP-014.
  *Done when:* a host can build and save a quiz in the browser.
- [ ] **BP-013 Curated question packs.** Seed packs from an open trivia source through a management command, with its licence checked and credited on the site.
  *Done when:* running the command twice adds no duplicates, and the credit is shown.
- [ ] **BP-014 Host-written questions.** Hosts write and edit their own questions in the browser (HTMX, outside the admin), in their organisation's packs, with source "host". Decide who reviews and publishes them: the host alone, another host in the organisation, or brainpint staff.
  *Done when:* a host can write a question, get it published by the agreed route, and add it to a quiz.

## Epic 2: Game core

*Target:* 2026-12-13

- [ ] **BP-020 Game state machine.** Plain, typed Python in `packages/game_core` with no framework imports: the states, inputs, events and views from `docs/game-core.md`, as pure functions that take a state and an input and return a new state and events, or a refusal. All three pacings (timed, host and mixed) and per-player extra time, even though the MVP only uses timed games.
  *Done when:* a test plays a whole game from lobby to finished.
- [ ] **BP-021 Answer checking, scoring and leaderboard.** One point per correct answer, speed doesn't matter, answers after a player's deadline are refused, and a player's last answer before their deadline counts; a leaderboard where tied players share a rank.
  *Done when:* unit tests cover scoring, late answers, repeat answers and ties.
- [ ] **BP-022 Property tests.** Hypothesis tests over random games for every rule in "Rules that must always hold" in `docs/game-core.md`: for example, scores never go down, late answers never score, extra time never shortens anyone's time, and no view reveals the answer while a question is open.
  *Done when:* the property tests pass and `game_core` has 100% coverage.
- [ ] **BP-023 Ports and in-memory adapters.** Typed interfaces (Protocols) for the event bus, game state store, game runner, broadcaster, question generator and payments, each with an in-memory or fake version for tests (a fake clock for the runner, a no-op broadcaster for polling).
  *Done when:* the game core tests run entirely on the in-memory adapters.

## Epic 3: A playable game, locally

*Target:* 2026-12-20

- [ ] **BP-030 Start a game.** Django freezes the chosen questions into a game snapshot, writes it to the game state store (Redis adapter) and publishes `game.created` (in-memory or Redis event bus for now). The app shows a short game code and a QR code. A game's venue is optional: a game between friends has none.
  *Done when:* starting a game writes the snapshot to Redis and shows the code and QR code.
- [ ] **BP-031 Join a game.** A FastAPI endpoint to join with a nickname and an optional extra-time choice, returning a short-lived signed player token (valid until the game ends) with an opaque player ID; the free tier's player limit is checked here.
  *Done when:* tests cover joining, a duplicate nickname, a bad code and a full game, and a player who comes back with their token (after a phone lock, a refresh or a lost connection) is the same player with the same score.
- [ ] **BP-032 Game state and answers.** FastAPI endpoints for the current game state and for submitting an answer, checked against the game core's rules; publishes `answer.submitted`.
  *Done when:* tests show an answer counts while the question is open and is rejected once it closes.
- [ ] **BP-033 Game runner.** An asyncio task in `services/workers` that moves the game on timers: open the question, wait, close answers, score, next question, finish.
  *Done when:* a game runs from start to finish on its own, and is tested with the fake clock.
- [ ] **BP-034 Big-screen view.** The host's screen for a laptop on a TV: the round title, question, countdown, correct answer and leaderboard, polling every 1-2 seconds with HTMX, built from the BP-005 designs.
  *Done when:* the big screen follows a whole game without being refreshed by hand.
- [ ] **BP-035 Phone view.** Mobile-first join page and answer screen, polling every 1-2 seconds with HTMX, built from the BP-005 designs. Accessible groundwork from the start: semantic HTML, real buttons, a polite ARIA live region that announces each change (new question, answer closed, your result) once using the view's version, and the extra-time choice on the join page. The player token is kept on the phone, so a lock, a refresh or patchy pub Wi-Fi never loses your place.
  *Done when:* a phone can join with the code and answer every question, and VoiceOver on an iPhone reads each new question and result once; a phone locked or refreshed mid-question carries on as the same player with the same score.
- [ ] **BP-036 TypeScript player client.** The phone's countdown timer and answer buttons in `frontend/player`, compiled with esbuild, type-checked in CI.
  *Done when:* the countdown matches the server's closing time to within a second, and the build runs in CI.
- [ ] **BP-037 Results and game history.** On `game.finished`, Django saves the results and leaderboard to PostgreSQL; a game history page for hosts.
  *Done when:* a finished game shows on the host's history page with its final leaderboard.
- [ ] **BP-038 Test game with friends (optional).** Run a quick game through a free tunnel (for example Cloudflare Tunnel) and write down what broke.
  *Done when:* a 10-question game has been played on several phones from start to final leaderboard.

## Epic 4: Local Kubernetes, Kafka and load testing

*Target:* 2026-12-27

- [ ] **BP-040 Helm chart.** A chart for Docker Desktop's Kubernetes: Django, FastAPI with several replicas, the worker, PostgreSQL and Redis.
  *Done when:* `helm install` runs the whole app and a game can be played on it.
- [ ] **BP-041 Kafka event bus adapter.** Redpanda or Strimzi on local Kubernetes, topics partitioned by game ID, and a consumer group for results.
  *Done when:* a game runs end to end with Kafka as the event bus.
- [ ] **BP-042 Polling load test baseline.** A Locust scenario with many players joining and answering; record requests per second and the delay until phones see a new question.
  *Done when:* the baseline numbers are written down in `loadtests/`.

## Epic 5: AWS infrastructure with CDK

*Target:* 2027-01-03

- [ ] **BP-050 CDK app.** A CDK app in Python in `infra/cdk` with separate dev and prod stacks.
  *Done when:* `cdk synth` works for both stacks.
- [ ] **BP-051 Network.** A VPC with private subnets, no NAT gateway, and gateway endpoints for S3 and DynamoDB.
  *Done when:* the network deploys and the cost estimate shows no NAT gateway.
- [ ] **BP-052 Data stores and static files.** Aurora Serverless v2 (PostgreSQL) set to pause when idle; a DynamoDB table for game state with TTL; S3 and CloudFront for static files and the player client.
  *Done when:* the stack deploys and the database pauses when idle.
- [ ] **BP-053 Settings and secrets.** Parameter Store for settings and Secrets Manager for the database credentials.
  *Done when:* no setting or secret is hard-coded in the stacks or the services.
- [ ] **BP-054 The NAT puzzle.** Timebox: 2 days. Try the network split and the Aurora Data API; fall back to a NAT instance if neither works cleanly. Write a decision record with screenshots from AWS's cost reports.
  *Done when:* the private code can reach Stripe, the ADR is written, and the idle cost estimate is under £5 a month.
- [ ] **BP-055 Deploy and destroy.** `cdk deploy` builds the dev stack from scratch and `cdk destroy` removes it cleanly.
  *Done when:* both have run successfully on an empty account region.

## Epic 6: MVP live on AWS

*Target:* 2027-01-10

- [ ] **BP-060 Django on Lambda.** The Lambda Web Adapter behind API Gateway (HTTP API).
  *Done when:* the platform pages load on AWS and the cold start time is recorded.
- [ ] **BP-061 FastAPI on Lambda.** Mangum behind API Gateway.
  *Done when:* joining and answering work on AWS.
- [ ] **BP-062 Custom domain.** Route 53, a certificate from ACM, and API Gateway and CloudFront on the custom domain.
  *Done when:* the site is served over HTTPS on the custom domain.
- [ ] **BP-063 DynamoDB game state adapter.** The game state store on DynamoDB, with records expiring after the game.
  *Done when:* the adapter passes the same contract tests as the in-memory and Redis versions.
- [ ] **BP-064 SQS and EventBridge event bus adapter.** Events on EventBridge, consumers on SQS with dead-letter queues.
  *Done when:* the adapter passes the event bus contract tests, and `game.finished` saves results on AWS.
- [ ] **BP-065 Step Functions game runner.** A Standard workflow with Wait states that moves the game on, calling the game core through Lambda.
  *Done when:* a whole game runs on Step Functions.
- [ ] **BP-066 Continuous deployment.** GitHub Actions deploying with OIDC (no stored access keys): tests, build, `cdk deploy`, and database migrations as a one-off step.
  *Done when:* merging to `main` deploys automatically.
- [ ] **BP-067 First friends' quiz.** Play on the live site on the weekend of 9-10 January and write down what broke.
  *Done when:* friends have played a full game on the live site, and the notes are filed as issues.

## Epic 7: Security and observability

*Target:* 2027-01-17

- [ ] **BP-070 Cognito for hosts.** A Cognito user pool for host sign-in on AWS; Django validates its tokens. Django auth stays for local use.
  *Done when:* hosts sign in through Cognito on AWS.
- [ ] **BP-071 Least privilege and encryption.** One least-privilege IAM role per Lambda, and one customer-managed KMS key on the DynamoDB table.
  *Done when:* each Lambda's role grants only what it uses, and the table is encrypted with the key.
- [ ] **BP-072 Logging, tracing and metrics.** Powertools for AWS Lambda: structured logs with no personal data, X-Ray tracing and custom metrics.
  *Done when:* one game can be followed across services in X-Ray.
- [ ] **BP-073 Dashboard and alarms.** A CloudWatch dashboard, and alarms for errors, throttles, dead-letter queue depth and failed Step Functions runs. Break something on purpose and check the alarm fires.
  *Done when:* an alarm has fired on a deliberate fault.
- [ ] **BP-074 AWS load test.** A Locust game with 500-1,000 simulated players against AWS; compare with the local numbers.
  *Done when:* the AWS numbers are recorded next to the local baseline.

## Epic 8: Payments (Stripe test mode)

*Target:* 2027-01-17

- [ ] **BP-080 Plans and entitlements.** Each account has a plan and limits (players per game, packs available); the free tier's limits are enforced when a game starts and when players join.
  *Done when:* tests show a free account can't go over its limits.
- [ ] **BP-081 Game pass checkout.** A one-off game pass through Stripe Checkout in test mode, with a visible "demo, no real payments" notice. Stripe keys live in Secrets Manager.
  *Done when:* paying with a Stripe test card unlocks a bigger game.
- [ ] **BP-082 Stripe webhook.** A small Lambda that checks the signature, records the event ID so a repeat delivery does nothing, and puts `payment.succeeded` on EventBridge; a rule routes it to the code that updates entitlements and sends a receipt email.
  *Done when:* tests cover a bad signature and a repeated event, and a test payment updates the account through EventBridge.

## Epic 9: Light build and wrap-up

*Target:* 2027-01-24

- [ ] **BP-090 AI question packs with Bedrock.** Generate a question pack from a topic through the question generator interface, with Guardrails filtering content, no personal data in logs, a daily call limit in code and a budget alarm. Generated packs start as drafts for review.
  *Done when:* a generated pack lands as a draft, and a blocked prompt is refused.
- [ ] **BP-091 Canary releases.** Canary deployments for the Lambdas through aliases, rolled back automatically on alarms.
  *Done when:* a deliberately broken release is rolled back by itself.
- [ ] **BP-092 Final README.** What it does, an architecture diagram, how to run it locally and on AWS, the decision records, the cost report and the load-test numbers.
  *Done when:* someone new can understand and run the project from the README alone.

## Epic 10: DVA-C03 study

*Target:* 2027-01-29

- [ ] **BP-100 Week 1 study: exam guide and baseline.** Read the DVA-C03 exam guide in full, start the Skill Builder Exam Prep Standard Course, and try the free Official Practice Question Set.
  *Done when:* the weak domains are written down.
- [ ] **BP-101 Week 2 study: IAM, Lambda and API Gateway.** Policies, roles and how a request is evaluated; Lambda and API Gateway basics; small boto3 and CLI exercises.
  *Done when:* the course sections are finished and the exercises run in your account.
- [ ] **BP-102 Week 3 study: DynamoDB and messaging.** DynamoDB keys, indexes, capacity modes, TTL and streams; S3, SQS, SNS and EventBridge.
  *Done when:* the course sections are finished.
- [ ] **BP-103 Week 4 study: Step Functions and Lambda in depth.** Standard versus Express, Wait states, error handling; Lambda concurrency, cold starts, versions, aliases and layers.
  *Done when:* the course sections are finished.
- [ ] **BP-104 Week 5 study: infrastructure as code.** CloudFormation basics, SAM and CDK; how deployments and rollbacks work.
  *Done when:* the course sections are finished.
- [ ] **BP-105 Week 6 study: deployment and CI/CD.** Deployment strategies, CodePipeline and CodeBuild, ECR and ECS basics, environments and configuration.
  *Done when:* the course sections are finished.
- [ ] **BP-106 Week 7 study: security and troubleshooting.** The Security and Troubleshooting and Optimization domains in depth; the first Tutorials Dojo practice exam with every wrong answer reviewed.
  *Done when:* the first practice exam is taken and reviewed.
- [ ] **BP-107 Week 8 study: practice exams.** Two or three full practice exams, a gap review against the exam guide, then the Official Practice Exam. Book the exam once scores are consistently above 720.
  *Done when:* practice scores are consistently above 720 and the exam is booked.
- [ ] **BP-108 Week 9: sit the exam.** Revise weak areas Monday to Wednesday, then sit DVA-C03 by Friday 29 January.
  *Done when:* the exam is sat, or a retake is booked.

## Epic 11: Accessibility for independent play

The aim: a blind or partially sighted player can join and play a whole game on their own phone with a screen reader, which makes brainpint a fit for charities and inclusive events. The MVP lays the groundwork (BP-020, BP-031, BP-035); this epic finishes the job.

- [ ] **BP-110 Accessibility audit.** Check every page against WCAG 2.2 AA with automated tools (axe in CI) and by hand with VoiceOver on iOS, TalkBack on Android and a keyboard alone; fix what fails.
  *Done when:* axe runs in CI with no violations, and a full game has been played with VoiceOver and with TalkBack with the screen turned off.
- [ ] **BP-111 Spoken game flow.** Every moment of a game is announced in a sensible order: round title and category, the question and its options with their letters, time warnings (for example at 10 seconds), answer locked in, the correct answer, your result and your rank.
  *Done when:* a screen reader user can follow a whole game without looking, and nothing is announced twice.
- [ ] **BP-112 Accessibility settings.** On the phone: extra time, larger text, high contrast, reduced motion and vibration on key moments, remembered on the device; on the big screen: larger text and reduced motion for the host.
  *Done when:* each setting works on its own and together, and is kept between games on the same phone.
- [ ] **BP-113 Testing with sight-loss charity users.** Run games with blind and partially sighted players through a charity or community group, and turn what they find into issues.
  *Done when:* at least one session has run and its findings are on the board.
- [ ] **BP-114 Accessibility statement.** A public page saying what has been tested, what is known not to work yet, and how to report a problem.
  *Done when:* the statement is linked from every page's footer.

## Epic 12: Leagues

Groups of friends, workplaces or pubs organise themselves into a league and play over a season, with a league table like fantasy football. This is what keeps people coming back.

- [ ] **BP-120 Player accounts.** Optional accounts for players (sign-in by email link, no password), so results can follow a player from game to game. Playing with just a nickname stays possible.
  *Done when:* a player can sign in, join a game as themselves, and see their past games.
- [ ] **BP-121 Create and join a league.** Anyone with an account can create a league, invite people with a code or link, and leave; the creator can remove members and hand over the league.
  *Done when:* a group can form a league with no help from an admin.
- [ ] **BP-122 Teams.** Players can play as a team, the way pub quizzes usually work: a team has a name and members, answers once per question (any member can answer, the last answer before the deadline counts), and the scoring and leaderboard rules apply to teams. A team can be part of a league and keep its name from week to week.
  *Done when:* a team game plays end to end, and a team keeps its name and members across games in a league.
- [ ] **BP-123 League scoring rules.** League points from each league game's results, for teams or individual players (for example by finishing position, with points for taking part), applied by a consumer of `game.finished`, with repeat deliveries ignored.
  *Done when:* league points are correct after a replayed `game.finished` event, shown by tests.
- [ ] **BP-124 Seasons and the league table.** A season of league games with a start and end date, a live league table and a final standings page, and a new season starting when one ends.
  *Done when:* a season can run from first game to final table.
- [ ] **BP-125 League reminders.** "Tonight's league game starts in an hour" by email or push notification (with BP-152), which members can turn off.
  *Done when:* members get a reminder before a scheduled league game, and can switch it off.

## Epic 13: Question sources and categories

Hosts choose where questions come from and what they're about: curated packs, their own questions, AI-generated questions, or a mix, by category.

- [ ] **BP-130 Quick quiz from categories.** The host picks categories (sports, culture, music, film or a mix), a number of rounds and a source for each round, and the app builds the quiz.
  *Done when:* a host can start a game from category choices alone in under a minute.
- [ ] **BP-131 AI rounds on demand.** Generate a round for a chosen category through the question generator (builds on BP-090), reviewed by the host before the game.
  *Done when:* a host can add a generated round, edit it and play it.
- [ ] **BP-132 Question quality reports.** Players can report a wrong or unclear question after the reveal; reports reach the pack's editor in the review workflow.
  *Done when:* a report on a curated question shows up in the admin's review queue.
- [ ] **BP-133 More categories.** Grow the category list (for example history, science, geography, food and drink) with curated packs for each.
  *Done when:* each new category has at least one published pack.

## Epic 14: Player invites

Organisers add players' email addresses or phone numbers to a game, and each player gets a personal link by email (with a QR code) or by SMS that takes them straight into the game. Players still never sign in to the Django app. This is the first time brainpint holds players' personal data, so the privacy rules come first.

- [ ] **BP-140 Invite privacy rules.** Decide how contacts are handled under UK GDPR, and record it in an ADR: the organiser is the controller and brainpint the processor; contacts live only in Django's PostgreSQL, never in the game core, events, the game state store or logs; they are used only to send that game's invite; how long they are kept; a privacy notice for organisers and players. Add a Notifier port (fake, local, AWS) to the ports table and update the personal data rule in CLAUDE.md.
  *Done when:* the decision record is accepted, CLAUDE.md is updated, and the privacy notice is linked from the invite pages.
- [ ] **BP-141 Player contacts on a game.** The organiser adds email addresses or phone numbers to a game, one at a time or as a pasted list, and removes them; addresses are validated and de-duplicated, and the organiser confirms they have the players' permission. Only the game's organiser can see its contacts.
  *Done when:* tests cover adding, removing, bad and duplicate contacts, and another organiser being refused.
- [ ] **BP-142 Personal join links and QR codes.** Each invite gets a signed, single-use link that expires when the game finishes and opens the join page with the game code filled in; the QR code holds the same link. The game API still only learns a nickname and an opaque player ID.
  *Done when:* tests cover a valid, reused, expired and tampered link, and the QR code scans to the same link.
- [ ] **BP-143 Email invites through Amazon SES.** Send invites through the Notifier port: Mailpit in Docker Compose locally, SES on AWS. An accessible email (plain text alongside HTML, the link as text as well as the QR code) with an unsubscribe link; bounces and complaints arrive through SNS and stop further emails to that address. Request SES production access.
  *Done when:* an invite sent from AWS arrives in an inbox, and a simulated bounce stops the next send.
- [ ] **BP-144 SMS magic links through Amazon SNS.** Send the join link by SMS through the Notifier port, with a registered UK sender ID, STOP to opt out, a per-game send limit and an SNS monthly SMS spend limit that keeps within the cost rule, covered by the budget alarm.
  *Done when:* an SMS invite arrives on a test phone, and sends are refused once the spend or per-game limit is reached.
- [ ] **BP-145 Contact retention and erasure.** A scheduled job deletes a game's contacts a set number of days after it finishes; an organiser can delete them sooner and a player can ask to be removed; unsubscribed addresses are kept only as a hash so they are not invited again.
  *Done when:* tests show contacts deleted on schedule and on request, and a test checks that no contact details reach the logs.

## Epic 15: After the MVP

- [ ] **BP-150 WebSockets locally.** FastAPI WebSockets with Redis pub/sub behind the broadcaster interface, scaling across pods; reconnect logic in the player client.
  *Done when:* a load test compares WebSockets with the polling baseline.
- [ ] **BP-151 WebSockets on AWS.** API Gateway WebSocket API, connection IDs in DynamoDB, thin Lambda handlers over the game core, and fan-out to 1,000 phones through SQS batches.
  *Done when:* a 1,000-player load test receives questions over WebSockets on AWS.
- [ ] **BP-152 Progressive web app.** Installable app with push notifications ("tonight's quiz starts in an hour").
  *Done when:* the app installs on a phone and a test notification arrives.
- [ ] **BP-153 Game chat for remote players.** A chat for players during a game, mainly for those playing remotely, over WebSockets (after BP-150): off by default, the host can turn it on or off at any time and remove messages, a basic profanity filter, nicknames only, and messages expire with the game data and stay out of logs. For screen readers, chat sits in its own region that is never announced automatically, so it never interrupts the question flow.
  *Done when:* players can chat during a game, the host can switch it off mid-game, and a VoiceOver run shows chat never interrupts a question.
- [ ] **BP-154 Live host mode.** The host controls the pacing from their phone instead of timers, or a mix of both. The game core supports both pacings from BP-020; this adds the host's controls.
  *Done when:* a host can move a game on by hand.
- [ ] **BP-155 Typed answers and picture rounds.** Typed answers with fuzzy matching in the game core; picture questions with image uploads to S3.
  *Done when:* both question types play end to end.
- [ ] **BP-156 Speed bonuses.** Fair timing that allows for clock differences across phones.
  *Done when:* property tests show the same answer time scores the same on any phone.
- [ ] **BP-157 Venue and quizmaster plans.** Venue subscription, pay per event and quizmaster plans in Stripe test mode, with usage metering from game events. Add a kind to `Organisation` (business or personal) so a group of friends can get personal pricing.
  *Done when:* a venue's monthly usage totals correctly from events.
- [ ] **BP-158 Bedrock AgentCore quiz agent.** An agent that builds a themed quiz from a brief, with limits on its tools and prompt-injection defences.
  *Done when:* the agent builds a quiz and refuses an injected instruction.
- [ ] **BP-159 AI code review in CI.** Amazon Q or Kiro reviewing pull requests.
  *Done when:* a pull request gets an automated review.
- [ ] **BP-160 Game analytics stream.** Kinesis or Data Firehose taking game events into S3 (check hourly billing first).
  *Done when:* game events land in S3 and can be queried.
- [ ] **BP-161 Containers on ECS Fargate.** The container route behind a load balancer with blue/green deployments, spun up for demos only.
  *Done when:* a blue/green deployment has run, and the stack has been torn down.
- [ ] **BP-162 EKS demo.** The Helm chart on EKS for a demo, torn down afterwards.
  *Done when:* the app has run on EKS and the cluster is deleted.
- [ ] **BP-163 Question pack marketplace.** Writers sell packs through Stripe Connect in test mode, with the editorial workflow at scale.
  *Done when:* a test purchase pays out to a test writer account.
- [ ] **BP-164 Native app.** React Native or Flutter on the same APIs.
  *Done when:* a game can be played from the native app.
