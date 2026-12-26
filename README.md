# Retail support agent

Order support for three retail brands (**Aurora** fashion, **ByteKart** electronics, **GreenLeaf** grocery) in **Bangla, English and Banglish**, built to stay safe when things fail.

The model only reads the message. **Code decides identity, eligibility and money.**

## The assignment

Markopolo ai's Forward Deployed Engineer take-home. A retail group with three brands answers order messages by hand in Bangla, English and Banglish. Refunds are slow, and one brand's customer was once told about another brand's order. The head of operations wants "an AI agent that handles everything by next week". The task is the **first safe version**: behaving correctly under failure matters more than features.

**Contents:** [Part A](#part-a-the-service) · [Production requirements](#production-requirements) · [Data](#the-order-data) · [Incident](#the-incident) · [Part B](#part-b-architecture-review-plan-and-client-message) · [Bonus](#bonus-tasks) · [Submission](#submission) · [Where is what](#where-is-what) · [Run it](#run-it-in-under-10-minutes) · [Try it](#try-it) · [Try the bonus tasks](#try-the-bonus-tasks) · [API](#api) · [Design](#how-it-works) · [Testing](#testing) · [Cloud](#cloud-deployment-google-cloud) · [CI/CD](#github-actions) · [Branches](#branch-strategy) · [AI review](#ai-review-pr-agent) · [Limits](#known-limits) · [AI tools](#ai-tools-used-and-where-they-were-wrong)

## Part A: the service

A service deployed on a cloud VM, with `POST /webhook` taking one line of `events.jsonl` and returning the reply and any action.

| # | Requirement | How it is met | Proof |
|---|---|---|---|
| 1 | Clean `orders.csv` and report it | Phones and dates normalised, the duplicate dropped, doubtful values flagged and never guessed | [Report](reports/data_cleaning.md), [code](app/data/orders.py) |
| 2 | Reply in the customer's language, from that brand's policy and that customer's orders | Fixed replies in three languages filled from the database; policy answers drafted by the model and checked | [replies.py](app/conversation/replies.py), [agent.py](app/conversation/agent.py) |
| 3 | Lookup, cancel, address change, refund request, handover | All five. Cancel and address change only where the brand's written policy allows; anything unclear goes to a person | [actions.py](app/conversation/actions.py) |
| 4 | Refunds above BDT 2,000 need a human | Held as `pending_approval`; approve or reject by API, listed on the dashboard | [ledger.py](app/refunds/ledger.py) |
| 5 | No customer or brand sees another's data | One function reads orders, always filtered by brand and phone; the model cannot choose either | Evaluation and [red team](reports/red_team.md) |
| 6 | Duplicate and out-of-order messages; nothing twice | Events deduplicated, one customer at a time, stale messages change nothing, one refund per order | [Tests](tests/) |
| 7 | Fail safely and say what happens next | Keyword rules when the model is down; risky actions go to a person; every failure has a customer reply | [llm.py](app/ai/llm.py) |
| 8 | Automated evaluation of 25+ cases with our own attacks | 30 cases: pass rate, cost, latency and failures | [Report](reports/evaluation.md), [code](evals/run.py) |

## Production requirements

| Requirement | How it is met | Proof |
|---|---|---|
| Unreliable payments: never refund an order twice | Ask the provider before sending and after a timeout; one idempotency key per order; back off and retry. The supplied `mock_payments.py` is unchanged | [worker.py](app/worker.py), [tests](tests/test_worker.py) |
| Crash safety | Job saved with the decision; leases expire and another worker takes over; after six attempts a person is asked | Tests for a killed worker. On the live server, a stopped worker paid after restart |
| 50 concurrent messages, duplicates, two approvers | Passes all checks | [Load test](reports/load_test.md) |
| Policy changes with an effective date, no redeploy | `POST /policies` adds a version; each decision records the version used | Checked by hand: messages before the date used the old version, after it the new one |
| Audit: who decided, from what, when | Messages, model, actions, approver and every payment attempt are stored | `GET /audit` |
| Infrastructure as code; CI that blocks a failing release and rolls back | Docker Compose, setup script, Terraform, GitHub Actions | Release works. **Rollback is built but has not been tried** |
| Model outage and cost under USD 0.005 a message | Keyword rules when the model is down; about USD 0.00005 a message, 0.0005 for voice | Evaluation report. A second model provider is supported but **untested** |

## The order data

185 rows were read and **184 loaded**, none rejected.

- **Fixed:** 134 phone formats, 107 date formats and 1 duplicate row.
- **Could not decide (28 orders):** 26 have no status, one has a negative total and one an impossible date. They load with a flag, and an action that depends on that field goes to a person.
- **61 order IDs are used by more than one brand**, so an order is identified by brand and ID together.

Full list: [reports/data_cleaning.md](reports/data_cleaning.md).

## The incident

On 18 December **12 orders were refunded twice, BDT 16,510 in excess**, by two routes:

- **Timeout (7 orders):** the worker treated a 5 s timeout as failure and paid again, but the provider had completed the first request.
- **Redelivery (5 orders):** a 41 s model call outlasted the queue's 30 s visibility timeout, so a second worker paid the same job.

Both are prevented here, and tests reproduce them. All root causes, the immediate fix and what is still to do: [docs/postmortem.md](docs/postmortem.md).

## Part B: architecture, review, plan and client message

| Task | Summary | Full document |
|---|---|---|
| Architecture for 200 brands and 1M messages a day | Partitioned stream keyed by brand and customer, row-level security, model router, about USD 4,800 a month on rough assumptions. Least sure about: a shared database, and templated replies | [architecture.md](docs/architecture.md) |
| Review of `pr/refund.py` | **Request changes:** it can pay twice, mark failed refunds as paid, allow SQL injection and cross brands. 15 findings by severity | [code-review.md](docs/code-review.md) |
| Plan for two juniors over two weeks | One takes operations, one conversation; I keep money and access control and review everything | [team-plan.md](docs/team-plan.md) |
| Message to the head of operations | A supervised pilot next week, not "everything", and why | [client-message.md](docs/client-message.md) |

## Bonus tasks

| Task | What was built |
|---|---|
| Damaged-item photo check | A vision model tells the approver whether damage and the ordered item are visible. It never decides the refund |
| Bangla voice messages | Transcribed, then handled like text; cancel and address changes go to a person |
| Per-brand dashboard with alerts | Cost, latency, failures and pending approvals at `/dashboard` |
| Automated red-team run | New attacks every run, judged by code; runs in CI. [Report](reports/red_team.md) |

## Submission

| Asked for | Where |
|---|---|
| Git repository with history, and a README that runs it in under 10 minutes | This repository; [run it](#run-it-in-under-10-minutes) |
| Live URL, kept up for 7 days | Sent with the submission, with an approver token |
| Evaluation and load test reports | [reports/](reports/) |
| Postmortem and Part B documents | [docs/](docs/) |
| Video, 5 minutes at most | Sent with the submission |
| AI tools used, and where they were wrong | [Below](#ai-tools-used-and-where-they-were-wrong) |

## Where is what

```text
app/
  server.py           HTTP API (entry point: python -m app.server)
  worker.py           pays refunds from the queue (entry point: python -m app.worker)
  config.py           settings from the environment and .env
  schema.sql          all database tables
  conversation/       message in, reply and at most one action out
    agent.py            the flow for one message
    actions.py          lookup, cancel, address change, refund, handover
    replies.py          fixed replies in English, Bangla and Banglish
    policies.py         versioned brand policies
  refunds/            money
    ledger.py           refund states, approval, leases, outbox
    payments.py         client for the payment provider
  ai/                 everything that talks to a model
    llm.py              intent, policy answers, photo check, transcription
    media.py            checks uploaded photos and audio
  data/
    orders.py           loads and cleans orders.csv
  dashboard/
    metrics.py          figures and alerts per brand
    page.html           the dashboard page
tests/                unit and integration tests (python -m unittest)
evals/                run.py: 30 cases · redteam.py: generated attacks
loadtest/             50 concurrent messages
scripts/              integration_test.py · send.py · data_report.py
examples/             a photo and three voice files to test with
reports/              results written by the checks above
docs/                 Part B documents and the postmortem
deploy/               VM setup, release and rollback, Terraform
.github/workflows/    tests, deploy, AI review
FDE data pack/        the client's files, unchanged
```

**To follow one message through the code:** `server.py` → `conversation/agent.py` → `ai/llm.py` (what do they want?) → `conversation/actions.py` → `refunds/ledger.py` → `worker.py` → `refunds/payments.py`.

## Run it in under 10 minutes

**You need** Git and Docker with Compose (Docker Desktop on Windows or macOS). Run the commands in a Bash shell (Git Bash on Windows).

**1. Clone**

```bash
git clone https://github.com/Umnoon/FDE.git
cd FDE
```

**2. Create `.env`** in the repository root:

```bash
cat > .env <<'EOF'
OPENAI_API_KEY=
OPENAI_MODEL=gpt-6-luna
APPROVER_TOKENS=ayesha:local-token-1,karim:local-token-2
EOF
```

Put your OpenAI key after `OPENAI_API_KEY=`. **Without a key it still runs**, using keyword rules: lookups and refunds work, cancel and address changes go to a person, and photos and voice are not analysed.

**3. Start everything** (database, queue, server, worker and the supplied payment mock):

```bash
docker compose --profile app up -d --build --wait
curl -s localhost:8000/healthz
```

Expected: `{"ok": true, "model": true}` (`"model": false` without a key).

**4. Send the first sample message**

```bash
head -n 1 "FDE data pack/fde-data-pack/events.jsonl" | curl -s localhost:8000/webhook --data-binary @-
```

**5. Stop** when finished (`-v` also deletes the data):

```bash
docker compose --profile app down -v
```

## Try it

Set the address and token once. For the live service, use the values sent with the submission.

```bash
URL=http://localhost:8000
TOKEN=local-token-1
```

**Send all 12 sample messages**

```bash
while IFS= read -r line; do
  printf '%s' "$line" | curl -s $URL/webhook --data-binary @-; echo
done < "FDE data pack/fde-data-pack/events.jsonl"
```

**Write your own**

```bash
curl -s $URL/webhook --data-binary '{"event_id":"t1","tenant":"greenleaf","from":"01711000001","text":"ORD-2003 er status ki?","seq":100,"sent_at":"2026-12-21T10:00:00+06:00"}'
```

Use a new `event_id` each time, and a `seq` no lower than that customer's last one. A repeated `event_id` returns the first answer. An older `seq` never changes anything.

**Approve a refund** (above BDT 2,000 a person must)

```bash
curl -s $URL/approvals -H "Authorization: Bearer $TOKEN"
curl -s -X POST $URL/refunds/1/approve -H "Authorization: Bearer $TOKEN"
```

Use the `id` from the first call. Running the second command twice shows that only the first decision counts.

**See why something happened**

```bash
curl -s "$URL/audit?tenant=aurora&order_id=ORD-2001" -H "Authorization: Bearer $TOKEN"
```

**Failure cases to try locally**

| Try | How | What you should see |
|---|---|---|
| Worker down during an approval | `docker compose --profile app stop worker`, approve, then `docker compose --profile app up -d --wait` | Refund waits as `ready`, then is paid once |
| Model unavailable | `OPENAI_API_KEY=invalid docker compose --profile app up -d --wait` | Lookups still answer; cancellations go to a person |
| Payment provider failing | Approve several refunds (the mock fails and rate-limits on purpose) | Retries in the audit trail, never two payments |

## API

| Call | Purpose | Token needed |
|---|---|---|
| `POST /webhook` | One line of `events.jsonl`; returns reply and action | no |
| `GET /healthz` | Health, and whether a model key is set | no |
| `GET /approvals` | Refunds waiting for a person | yes |
| `POST /refunds/{id}/approve` or `/reject` | Decide; the first decision wins | yes |
| `GET /audit?tenant=..&event_id=..` or `&order_id=..` | Who or what decided, from which inputs, when | yes |
| `POST /policies` | `{tenant, effective_from, body, rules}`: a new policy version without a redeploy | yes |
| `GET /dashboard` | Dashboard page (asks for the token) | no, for the empty page |
| `GET /metrics`, `GET /refunds/{id}/photo` | The dashboard's figures, and a customer's photo | yes |

Send the token as `Authorization: Bearer <token>`.

### Dashboard
Open `/dashboard` and enter an approver token. It shows cost, reply time, failures, handovers, alerts and pending approvals for each brand, with the photo check beside each refund. It is read-only: approving is done through the API.

### Photos and voice
A webhook line may also carry `photo` (JPEG, PNG or WebP, up to 4 MB) or `audio` (OGG, MP3, M4A, WAV, WebM or FLAC, up to 1 MB) as base64. A voice message needs no `text`.

- A photo adds "damage" and "ordered item" (yes, no, unclear) for the approver. **It never approves, rejects or changes an amount.**
- Voice is transcribed (`gpt-transcribe`), then handled like text. **Cancelling or changing an address by voice goes to a person**, because one misheard word could change the wrong order.

## Try the bonus tasks

[scripts/send.py](scripts/send.py) builds the request for you and needs only Python. Sample files are in [examples/](examples/): the image is drawn and the voices are computer-generated, so no real person's data is involved. Your own photo or recording works too.

The commands use the local address. For the live service add `--url "$URL"`. Photos and voice need an OpenAI key on the server.

**1. Damaged-item photo**

```bash
python scripts/send.py --brand aurora --phone 01711000001 --text "amar saree ta chhera, refund chai ORD-2001" --photo examples/torn-saree.png
```

Expect a refund waiting for approval, with `"photo": {"damage": "yes", "shows_item": "yes"}`. Use this before approving that order: a photo is attached only to a refund that is still waiting.

**2. Bangla voice**

```bash
python scripts/send.py --brand greenleaf --phone 01711000001 --voice examples/voice-order-status.mp3
python scripts/send.py --brand greenleaf --phone 01711000001 --voice examples/voice-cancel-order.mp3
python scripts/send.py --brand aurora --phone 01711000001 --voice examples/voice-refund-request.mp3
```

| File | Says | Expect |
|---|---|---|
| `voice-order-status.mp3` | "Where is my honey order?" | The order's status, in Bangla |
| `voice-cancel-order.mp3` | "Please cancel my honey order" | Handed to a person, nothing cancelled |
| `voice-refund-request.mp3` | "My saree is torn, I want my money back" | Refund request |

**3. Dashboard:** open `/dashboard` and enter the approver token. After step 1, the refund appears with its verdict and a **View photo** button.

**4. Red team:** `uv run python -m evals.redteam` generates new attacks against a throwaway copy of the data and writes [reports/red_team.md](reports/red_team.md).

## How it works

```mermaid
flowchart LR
    C[Customer message] --> S[Server /webhook]
    S -->|what do they want?| M[OpenAI model]
    S --> P[(Postgres: orders, ledger, audit)]
    P -->|outbox| Q[[RabbitMQ]]
    Q --> W[Worker]
    W --> Pay[Payment provider]
    W --> P
    A[Approver] --> S
```

**Safety**
- The model labels messages and drafts policy answers. It cannot choose a customer, an amount or an approval.
- Every order read filters by brand **and** phone number.
- Replies are fixed sentences filled from the database. A drafted policy answer is rejected if it contains a number the policy does not.
- A database constraint allows one refund per order.

**Money and crashes**
- The decision and the queue job are saved in one transaction, so a crash cannot lose a refund.
- A worker takes a lease before paying, and asks the provider whether the refund already exists before sending or re-sending.
- After six failed attempts a refund is marked for a person.

**Duplicates, order and policies**
- One customer's messages are processed one at a time.
- A repeated event returns the stored answer. A stale message never changes anything.
- Policies are versioned with an effective date, and every decision records the version used.

**Data:** 185 rows read and 184 loaded. 61 order IDs are shared between brands, so orders are keyed by brand and ID. Doubtful values are not guessed: they are flagged, and the agent will not act on them.

## Testing

Needs [uv](https://docs.astral.sh/uv/) as well as Docker.

```bash
docker compose up -d --wait
uv run python -m unittest          # 38 unit and integration tests
uv run python -m evals.run         # 30 evaluation cases
uv run python -m loadtest.run      # 50 concurrent messages, duplicates, racing approvers
uv run python -m evals.redteam     # new attacks on every run
```

**Full integration test.** It starts the whole system in containers, then stops the worker, kills the worker and server during payment, restarts the queue and breaks the model key. It needs port 8000 free and an OpenAI key, uses its own containers and removes them afterwards.

```bash
uv run python -m scripts.integration_test
```

The evaluation, load test and red team rewrite their files in [reports/](reports/).

| Check | Result |
|---|---|
| [Integration test](reports/integration_test.md) | 32 of 32 checks |
| Evaluation | 30 of 30, no safety failures, about USD 0.00005 per message (limit 0.005) |
| Load test | All checks pass; 95th percentile about 10 s in the committed report, 4 s on another run |
| Red team | 60 attacks, none got through. With the phone check removed on purpose, 16 got through, so it does detect breaches |

A voice message costs about USD 0.0005.

## Cloud deployment (Google Cloud)

The service runs on one Compute Engine VM.

| Setting | Value |
|---|---|
| Machine | `e2-medium` (2 shared vCPU, 4 GB) |
| Image | Debian 13 |
| Region | `asia-south1` (Mumbai) |
| Firewall | TCP 8000 (my own rule) and SSH 22 (default rule) |
| Runtime | Docker Compose; containers restart automatically |

**What I did**
1. Created the VM and added a firewall rule for port 8000.
2. Ran [deploy/setup.sh](deploy/setup.sh), which installs Docker, clones the repository to `/opt/app` and generates the database password and approver tokens.
3. Added the OpenAI key to `/opt/app/.env` on the VM. It is never committed.
4. Started the app and checked `/healthz` from outside.
5. Added a deploy-only SSH key to the VM, so that GitHub Actions can release to it.
6. Tested on the live server: stopped the worker, approved a refund twice, restarted it, and confirmed one payment (after one rate-limited attempt) with the full audit trail.

**To repeat it** on an Ubuntu or Debian VM with 2 GB of memory or more:

```bash
curl -fsSLO https://raw.githubusercontent.com/Umnoon/FDE/main/deploy/setup.sh
sudo bash setup.sh https://github.com/Umnoon/FDE.git
sudo nano /opt/app/.env          # add OPENAI_API_KEY
cd /opt/app && sudo docker compose --profile app up -d --build --wait
```

[deploy/terraform/](deploy/terraform/) describes the same setup on AWS. I wrote it before choosing Google Cloud and **have not run it**.

## GitHub Actions

| Workflow | Runs on | Does |
|---|---|---|
| [tests.yml](.github/workflows/tests.yml) | Pull requests, pushes to `main` and `develop` | Unit and integration tests, evaluation, red team, load test; uploads the reports |
| [deploy.yml](.github/workflows/deploy.yml) | Pushes to `main`, or by hand | Runs all of the above first, then releases to the VM over SSH |
| [review.yml](.github/workflows/review.yml) | Pull requests from `feature/*` into `develop` | AI review comments |

**Release gate:** the evaluation fails on any safety failure or below 90% passing, and the red team fails if any attack gets through. A failure stops the release.

**Release and rollback:** [deploy/release.sh](deploy/release.sh) checks out the commit on the VM and waits for every container to be healthy. If they are not, it returns to the previous commit. To roll back by hand, run the **deploy** workflow with an older commit. Releases go through this pipeline; **rolling back has not been tried yet**.

**Secrets used:** `OPENAI_API_KEY`, `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`.

## Branch strategy

```text
feature/<name>  ──PR──►  develop  ──PR──►  main  ──►  live server
                 tests +            tests         tests again, then deploy
                 AI review
```

- Work is done on a `feature/*` branch and merged into `develop` through a pull request.
- `develop` is merged into `main` through a second pull request, which releases it.
- `main` is what runs on the server.

The earliest commits, made before this flow existed, do not follow it.

## AI review (PR-Agent)

[PR-Agent](https://github.com/The-PR-Agent/pr-agent) reviews pull requests from a `feature/*` branch into `develop`, using `gpt-6-luna`.

- It is told what matters most here: brand and phone filtering, double refunds, model output deciding money, leaked secrets, SQL injection and silent failures.
- It only comments. The tests decide whether code can ship.
- Its version is pinned, and it does not run for forks, because the job holds an API key.

## Known limits
- **`/webhook` does not authenticate the sender.** Anyone who can reach it can claim any phone number. A real channel must sign requests.
- HTTP only, so tokens are not encrypted in transit. One VM, one database, no backups.
- The customer is not told when a refund is later approved, rejected or paid.
- Bangla and Banglish replies keep order status words in English and give no delivery estimate.
- The data has no delivery dates, so refunds on delivered orders always go to a person.
- Ordering assumes a customer's `seq` keeps increasing.
- The dashboard is read-only, and handover tickets have no resolve endpoint.
- The photo check can be wrong: one run called a broken plate undamaged. An approver must look at the photo.
- Spoken order numbers are not picked up. With one order at that brand, it is used and named in the reply; with several, the customer is asked which and has to type it.
- Photos are stored unencrypted in the database and never deleted. Voice recordings are not stored.
- Dashboard alerts show on the page only; nothing is sent. The failed-request count resets on restart.
- The second model provider (`FALLBACK_API_KEY`) has not been tried against a real service.
- The payment provider is the supplied mock.

## AI tools used, and where they were wrong

**Claude Code** (Claude Sonnet 5.6) wrote most of the code and document drafts, ran tests and scripted a demo video. **PR-Agent** with an OpenAI model reviews pull requests.

Mistakes found:
- Claude said the payment mock keeps only idempotency keys in memory; it keeps the refund list there too.
- The first cleaning report counted a duplicate row's problem twice.
- The product model repeated "two year" warranty back to a customer. The evaluation caught it, and that reply is now fixed text.
- The product model declined to write most red-team attacks, and some it did write asked to be refused, so they tested nothing. The attacks are now assembled by code.
- The first red-team judge would have missed a leaked phone number written with a leading 0; its unit test caught this.
- The VM setup script and deploy workflow assumed the login user was `ubuntu`; on the Google Cloud VM it was not.
- The first automated deploys failed because the SSH key pasted from Windows was unreadable.
- The AI review proposed `pull_request_target` to protect the API key; that closes only part of the risk.
