# Growing to 200 brands and 1,000,000 messages a day

1M a day averages 12 messages a second; plan for 10x peaks (~120/s).

```mermaid
flowchart LR
  C[Channels] --> G[API gateway<br/>verifies signature, rate limits per brand]
  G --> Q[[Message stream<br/>partitioned by brand + customer]]
  Q --> W[Stateless agent workers]
  W <--> M[Model router<br/>primary, fallback, rules]
  W <--> P[(Postgres<br/>row-level security)]
  W --> O[Outbound replies]
  P -->|outbox| R[[Refund queue]]
  R --> RW[Refund workers] --> PAY[Payment provider]
  A[Approver console] --> P
  P --> Au[(Audit archive<br/>object storage)]
  W & RW --> Mon[Metrics, traces, alerts]
```

## Data isolation
- The brand and customer come from a signed channel envelope, never from text.
- Every table carries `tenant`; Postgres row-level security enforces it, so a missed `WHERE` returns nothing.
- Per-brand encryption keys and provider credentials. A brand with stricter needs moves to its own database without code change.

## Queues and ordering
- A partitioned stream (Kafka, or SQS FIFO) keyed by brand + customer: one customer is processed in order, customers in parallel.
- A queue preserves arrival order, not the customer's `seq`. Keep the current rule (a late, older message never changes anything) and add a short wait when a gap is seen.
- Delivery is at-least-once everywhere; unique event IDs and the refund ledger make that safe.
- `/webhook` changes from reply-in-response to accept-and-reply-later.

## Models
- A small model labels the message; replies are templates filled from the database. Larger models only for measured failures.
- Router with timeouts and a circuit breaker: primary, second provider, keyword rules that never change an order.
- Release model or prompt changes behind the evaluation, then to 1% of traffic.

## Monthly cost (rough assumptions, not quotes)
| Item | USD |
|---|---|
| Model: 30M messages x about 0.00005 measured here | 1,500 |
| Agent and refund workers | 800 |
| Postgres with replica | 1,500 |
| Stream and queue | 400 |
| Logs, metrics, audit storage | 600 |
| **Total** | **about 4,800** |

The model figure comes from short test messages; long conversations or policies could multiply it.

## Monitoring and alerts
Per brand: latency, cost, fallback rate, handover rate, queue age, pending approvals, `needs_human` refunds, provider error rate. Page on any reconciliation mismatch, cross-tenant denial spikes, or oldest job over 5 minutes. A daily job compares the ledger with the provider.

## Rollback
- Immutable images; canary one worker group, roll back automatically on error or evaluation regression.
- Database changes are additive first, removed a release later, so old code still runs.
- Policies and prompts are versioned rows: roll back by publishing the previous one.
- A switch per brand stops actions (answers only) without a deploy.

## The two choices I am least sure about
1. **One shared database with row-level security** rather than one per brand. It is far cheaper to run at 200 brands, but one policy mistake affects all of them.
2. **Templated replies** rather than model-written ones. They cannot leak or invent, but they feel stiff and handle unusual questions badly; we may be handing over more than customers or the client will accept.
