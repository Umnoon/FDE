# Two weeks, two junior engineers

I own the money and access-control code and review every change. Juniors A and B own the rest.

| | Engineer A: operations | Engineer B: conversation |
|---|---|---|
| Week 1 | Approve and reject buttons on the dashboard; handover queue with resolve; daily reconciliation report | Evaluation set from 200 anonymised real messages; better Bangla and Banglish replies; delivery estimates from policy |
| Week 2 | Send the dashboard's alerts to the on-call person; HTTPS, backups and a restore drill | Signed webhook integration with the real channel; customer notification after approval; fallback provider drill |
| Done when | A support lead approves and resolves without help | Real-message pass rate agreed with the client, zero safety failures |

**Me:** webhook authentication and identity, row-level security, delivery dates and return windows with the client, shadow mode (agent drafts, humans send), then go-live for one brand.

## What we will not build
Automatic approval above BDT 2,000, automatic refunds for delivered goods, model-written promises, multi-region.

Voice messages, the photo check and the dashboard exist as prototypes. None of us will spend these two weeks hardening voice or photos, and the pilot channel will send **text only**. Longer term the dashboard's figures move to a monitoring tool.

## How I check their work
- Small pull requests into `develop`; tests, evaluation and AI review must run, and I review each one. The AI review advises only.
- Every bug fix starts with a failing test.
- Anything touching orders, refunds or identity needs my approval and a test for the wrong-customer and repeated-request cases.
- 30-minute daily pairing; each Friday they demo a failure case, not only the success.
- In week 2 I kill the worker and the database during their demo and we watch it recover.
