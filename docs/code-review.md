# Review of `pr/refund.py`

**Verdict: request changes. Please do not merge.** Thanks for getting an end-to-end path working. The main issue is that this code can lose money in several ways, so let's go through it together. Ordered by severity.

## Critical: money
1. **Line 21: marked refunded even when every attempt failed.** The loop ends the same way on success and failure, so a customer is told they were paid when they were not, and nobody retries. Update only after a confirmed success; otherwise record `failed` or `unknown`.
2. **Lines 12-20: can pay twice.** No idempotency key, so a request that times out after the money moved is sent again. Send one stable key per order, and ask the provider before retrying.
3. **Lines 7-11: nothing stops a second refund.** `status` is read and never checked; two calls, or two concurrent ones, both pay. Use a refund table with a unique (tenant, order_id) and claim the row before paying.
4. **Line 7: the caller supplies `amount` and `approved`.** Anyone who can call this can set `approved=True` or any amount. Take the amount from the order; record approval server-side with the approver's identity.
5. **Lines 9-10: bad amounts pass.** Negative values skip approval, and `float("nan") > 2000` is False. Money should be integers, validated as positive and no more than the order total.

## Critical: security
6. **Lines 8 and 21: SQL injection.** An `order_id` of `x' OR '1'='1` marks **every** order refunded. Use `?` parameters.
7. **Lines 8 and 21: no tenant filter.** Brands reuse order IDs (ORD-2001 exists at two), so this reads and updates another brand's order. Filter by tenant everywhere and send it to the provider.
8. **Lines 3 and 23: secret in code and logs.** Load it from the environment and never log it. If a real key was ever committed, rotate it: deleting the line does not remove it from history.

## High: reliability
9. **Line 14: no timeout.** A hung provider hangs the request forever.
10. **Lines 19-20: `except Exception: pass`.** Failures vanish. Catch network errors, log them, and treat a timeout as *unknown*.
11. **Lines 12-18: immediate retries on any status.** Back off on 429/500; do not retry other 4xx.
12. **Line 8: missing order.** `row` may be `None`, yet a refund is still sent.
13. **Line 5: one shared SQLite connection across threads** (`check_same_thread=False`), with no transaction.

## Medium
14. **Line 15: request shape.** The provider expects `tenant`, `order_id`, `amount_bdt`; this sends `order`, `amount`.
15. **Line 24: no audit trail and no tests.** Record who decided, from what and when. Please add tests for timeout, 500, duplicate call and injection.

**Suggested next step:** let's pair for an hour on the state model (requested, approved, sending, succeeded or unknown). Once that is right most of these disappear. `app/refunds/ledger.py` and `app/worker.py` show one approach.
