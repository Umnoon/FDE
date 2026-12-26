# Postmortem: duplicate refunds, 18 December 2026

## Impact
**12 orders were refunded twice. Excess paid: BDT 16,510.**

| Order | Extra BDT | Path | Order | Extra BDT | Path |
|---|---|---|---|---|---|
| ORD-3004 | 820 | timeout | ORD-3033 | 1,900 | redelivery |
| ORD-3007 | 1,900 | redelivery | ORD-3040 | 820 | timeout |
| ORD-3013 | 1,600 | timeout | ORD-3046 | 1,600 | redelivery |
| ORD-3020 | 1,600 | redelivery | ORD-3049 | 820 | timeout |
| ORD-3022 | 1,450 | timeout | ORD-3058 | 1,450 | timeout |
| ORD-3031 | 1,900 | timeout | ORD-3059 | 650 | redelivery |

Basis: two `payment.request` lines per order in `worker.log`. That both moved money rests on the report that the provider completes slow requests. Confirm each against the provider's records before recovering money.

## What happened
- **Timeout path (7 orders).** The worker gave up after 5 s. The provider answers slow requests after about 8 s and completes them. The worker retried, paying again.
- **Redelivery path (5 orders).** The model call took 41 s; the queue made the message visible again after 30 s. A second worker processed and paid it, then the first one finished and paid too. Example, ORD-3007: paid at 02:04:45 by worker-2 and 02:04:52 by worker-1.

## Root causes
1. A timeout was treated as failure, when the outcome was unknown.
2. Retries did not ask the provider what had happened, and evidently used no effective idempotency key (the log shows none).
3. The payment timeout (5 s) was shorter than the provider's normal slow response (8 s).
4. The visibility timeout (30 s) was shorter than processing could take (41 s+).
5. Nothing claimed the refund or checked "already refunded" immediately before paying.
6. A slow model call sat between receiving the job and paying.
7. No reconciliation or alert: Finance found it from customers' accounts.

## Immediate fix
Pause the refund consumer. Reconcile every refund since the worker was deployed, not only this night, against the provider. Record the 12 and agree recovery with Finance. Do not resume until a unique refund record and check-before-send are in place.

## Permanent change (built in this repository)
| Cause | Control |
|---|---|
| 1, 2 | Ask `GET /refunds` before every send and after a timeout; one idempotency key per order |
| 4, 5 | One refund row per (brand, order), claimed with a lease before paying; a duplicate message does nothing |
| 6 | No model call on the payment path; the queue carries only a refund ID |
| 3 | 5 s timeout kept, because a timeout is now safe: the outcome is checked, not assumed |

**Still to do:** a daily reconciliation job, and alerts on `needs_human`, unknown outcomes and queue age.

**Can it happen again?** Not through these two paths; tests reproduce both. A refund made outside this system for the same order would be caught only if it went through the same provider.
