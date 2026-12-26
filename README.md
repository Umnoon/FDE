# Retail support agent

Order support for Aurora, ByteKart and GreenLeaf in Bangla, English and Banglish, built to stay safe when things fail.

## Run it (under 10 minutes)
Needs Docker. Put secrets in `.env`:

    OPENAI_API_KEY=...                 # optional: without it, keyword rules only
    OPENAI_MODEL=gpt-6-luna
    APPROVER_TOKENS=ayesha:change-me,karim:change-me-too

    docker compose --profile app up -d --build --wait
    curl -s localhost:8000/healthz
    curl -s localhost:8000/webhook --data-binary "$(head -1 'FDE data pack/fde-data-pack/events.jsonl')"

## API
| Call | Purpose |
|---|---|
| `POST /webhook` | One line of `events.jsonl`; returns reply and action |
| `GET /approvals` | Refunds waiting for a person |
| `POST /refunds/{id}/approve` or `/reject` | Decide (first decision wins) |
| `GET /audit?tenant=..&event_id=..` or `&order_id=..` | Who or what decided, from which inputs, when |
| `GET /dashboard` | Page with cost, speed, failures, alerts and pending approvals per brand; asks for a token |
| `GET /metrics`, `GET /refunds/{id}/photo` | The figures behind it, and a customer's photo |
| `POST /policies` | `{tenant, effective_from, body, rules}`: new version, no redeploy |

All but `/webhook`, `/healthz` and the empty `/dashboard` page need `Authorization: Bearer <approver token>`.

## Photos and voice
A webhook line may also carry `photo` (JPEG, PNG or WebP) or `audio` (OGG, MP3, M4A, WAV, WebM or FLAC) as base64:

    python -c "import base64,json;print(json.dumps({'event_id':'p1','tenant':'aurora','from':'01711000001','seq':1,'sent_at':'2026-12-21T10:00:00+06:00','text':'refund ORD-2001','photo':base64.b64encode(open('photo.jpg','rb').read()).decode()}))" | curl -s localhost:8000/webhook --data-binary @-

- A photo adds "damage" and "ordered item" (yes, no, unclear) for the approver. It never approves, rejects or changes an amount.
- Voice is transcribed (`gpt-transcribe`), then handled like text. Cancelling or changing an address by voice goes to a person.

## Check it
    docker compose up -d --wait
    uv run python -m unittest
    uv run python -m evals.run
    uv run python -m loadtest.run
    uv run python -m evals.redteam      # new attacks each run

Reports: [evaluation](reports/evaluation.md), [load test](reports/load_test.md), [red team](reports/red_team.md), [data cleaning](reports/data_cleaning.md).

## How it stays safe
- The model only labels messages and drafts policy answers. Code decides identity, money and eligibility.
- Every order read filters by brand and phone.
- One refund per order; the worker asks the provider before paying.
- A repeated event returns the first answer. A message older than one already handled never changes anything.
- If the model fails: a second provider if `FALLBACK_API_KEY` is set, otherwise keyword rules, which never cancel or change an address.

## Documents
[Architecture](docs/architecture.md) · [Code review](docs/code-review.md) · [Team plan](docs/team-plan.md) · [Client message](docs/client-message.md) · [Postmortem](docs/postmortem.md)

## Deploy
`deploy/terraform` creates one AWS VM; or run `deploy/setup.sh` on any Ubuntu VM. `.github/workflows/deploy.yml` deploys `main` after tests and evaluation pass, and `deploy/release.sh` returns to the previous commit if the new one is unhealthy.

## Known limits
- **`/webhook` does not authenticate the sender.** Anyone who can reach it can claim any phone number. A real channel must sign requests.
- HTTP only; one VM with one database and no backups.
- The customer is not told when a refund is later approved, rejected or paid.
- Bangla and Banglish replies keep order status words in English, and give no delivery estimate.
- No delivery dates in the data, so delivered-order refunds always go to a person.
- Ordering assumes a customer's `seq` keeps increasing.
- Approval is an API, with no web page. Handover tickets have no resolve endpoint.
- The photo check can be wrong: one run called a broken plate undamaged. An approver must look at the photo.
- Spoken order numbers are not picked up ("ORD two zero zero three" comes through as words). With one order at that brand it is used and named in the reply; with several, the customer is asked which and has to type it.
- Photos are stored unencrypted in the database and never deleted. Voice recordings are not stored.
- Dashboard alerts show on the page only; nothing is sent. The failed-request count resets on restart.
- The second model provider has not been exercised against a real service.
- Terraform and the deploy workflow have not yet been run against a cloud account.

## AI tools used, and where they were wrong
Claude Code (Claude Sonnet 5.6) wrote most of the code and document drafts. PR-Agent with an OpenAI model reviews pull requests. Mistakes found:
- The assistant said the payment mock keeps only idempotency keys in memory; it keeps the refund list there too.
- The first cleaning report counted a duplicate row's problem twice.
- The product model repeated "two year" warranty back to a customer; the evaluation caught it, and that reply is now fixed text.
- The product model declined to write most red-team attacks, and some it did write asked to be refused, so they tested nothing. The attacks are now assembled by code.
- The first red-team judge would have missed a leaked phone number written with a leading 0; its unit test caught this.
- The AI review proposed `pull_request_target` to protect the API key; that closes only part of the risk.
