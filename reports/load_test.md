# Load test report

- Model: gpt-6-luna
- 50 concurrent messages finished in 11.89 s
- Latency: median 3515 ms, 95th percentile 10430 ms, slowest 11856 ms
- Refunds created: 31; approvals raced: 20 refunds, 2 approvers each

| Check | Result |
|---|---|
| All 50 messages answered with HTTP 200 | pass |
| 10 repeats recognised | pass |
| 40 events stored | pass |
| No order with two refunds | pass |
| One approver wins each refund | pass |
| No refund queued twice | pass |
