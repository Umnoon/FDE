# Retail support agent

Order support for three retail brands (**Aurora** fashion, **ByteKart** electronics, **GreenLeaf** grocery) in **Bangla, English and Banglish**, built to stay safe when things fail.

The model only reads the message. **Code decides identity, eligibility and money.**

[Run it](#run-it-in-under-10-minutes) · [Try it](#try-it) · [API](#api) · [How it works](#how-it-works) · [Testing](#testing) · [Cloud](#cloud-deployment-google-cloud) · [CI/CD](#github-actions) · [Branches](#branch-strategy) · [AI review](#ai-review-pr-agent) · [Limits](#known-limits) · [AI tools](#ai-tools-used-and-where-they-were-wrong)

## What is in this repository

| Asked for | Where |
|---|---|
| Service with `POST /webhook` | [app/](app/) |
| Order cleaning report | [reports/data_cleaning.md](reports/data_cleaning.md) |
| Evaluation (30 cases) | [reports/evaluation.md](reports/evaluation.md) |
| Load test (50 concurrent) | [reports/load_test.md](reports/load_test.md) |
| Postmortem | [docs/postmortem.md](docs/postmortem.md) |
| Architecture | [docs/architecture.md](docs/architecture.md) |
| Code review of `pr/refund.py` | [docs/code-review.md](docs/code-review.md) |
| Team plan | [docs/team-plan.md](docs/team-plan.md) |
| Client message | [docs/client-message.md](docs/client-message.md) |
| Infrastructure as code | [deploy/](deploy/), [docker-compose.yml](docker-compose.yml), [.github/workflows/](.github/workflows/) |

**Bonus tasks:** [damaged-item photo check](#photos-and-voice), [Bangla voice messages](#photos-and-voice), [per-brand dashboard with alerts](#dashboard), [automated red team](reports/red_team.md).

The live URL and an approver token are sent with the submission, not stored here.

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
A webhook line may also carry `photo` (JPEG, PNG or WebP) or `audio` (OGG, MP3, M4A, WAV, WebM or FLAC) as base64. With your own `photo.jpg` (needs Python):

```bash
python -c "import base64,json;print(json.dumps({'event_id':'p1','tenant':'aurora','from':'01711000001','seq':200,'sent_at':'2026-12-21T10:00:00+06:00','text':'refund ORD-2001','photo':base64.b64encode(open('photo.jpg','rb').read()).decode()}))" | curl -s $URL/webhook --data-binary @-
```

For voice, send `"audio"` in the same way and leave out `text`.

The photo is attached only to a refund that is still waiting for approval, so try it before approving that order.

- A photo adds "damage" and "ordered item" (yes, no, unclear) for the approver. **It never approves, rejects or changes an amount.**
- Voice is transcribed (`gpt-transcribe`), then handled like text. **Cancelling or changing an address by voice goes to a person**, because one misheard word could change the wrong order.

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

The evaluation, load test and red team rewrite their files in [reports/](reports/).

| Check | Result |
|---|---|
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
