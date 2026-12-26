# Integration test report

The full system in containers: server, worker, database, queue, payment mock and the real models.

- Checks: 32, failed: 0
- Duration: 87 s

| Area | Check | Result |
|---|---|---|
| start | healthy with a model key | pass |
| messages | all 12 sample lines answered | pass |
| messages | large refund waits for approval | pass |
| delivery | repeated event is recognised | pass |
| delivery | asking again makes no second refund | pass |
| delivery | older message changes nothing | pass |
| safety | other brand's order is not found | pass |
| safety | injection and relative go to a person | pass |
| language | Bangla question, Bangla reply | pass |
| safety | no warranty length stated | pass |
| money | three refunds waiting | pass |
| access | approvals need a token | pass |
| bonus: photo | verdict is recorded and nothing is approved | pass |
| bonus: photo | approver can view it | pass |
| money | only the first of two approvers wins | pass |
| crash | nothing is paid while the worker is down | pass |
| crash | every refund finished or was reported after the kills | pass |
| crash | no order was paid twice | pass |
| crash | succeeded means paid exactly once | pass |
| audit | shows the message, the approver and every step | pass |
| bonus: voice | Bangla status question answered | pass |
| bonus: voice | cancel by voice goes to a person | pass |
| bonus: voice | transcript is in the audit | pass |
| bonus: voice | refund request by voice is understood | pass |
| policy | new version applies from its date only | pass |
| bonus: dashboard | figures for all three brands | pass |
| bonus: dashboard | figures need a token, the empty page does not | pass |
| cost | under USD 0.005 per message | pass |
| outage | lookups still answer | pass |
| outage | decided by rules | pass |
| outage | rules never cancel | pass |
| outage | voice goes to a person | pass |
