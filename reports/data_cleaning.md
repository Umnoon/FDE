# Order data cleaning report

- Rows read: 185
- Orders loaded: 184
- Loaded with at least one undecided field: 28
- Order IDs used by more than one brand: 61 (orders are keyed by brand and order ID)

## Fixed (242)

- date format D Mon YYYY: 46
- phone format: 134
- date format DD/MM/YYYY: 61
- duplicate row: 1

| Line | Brand | Order | Problem | Detail |
|---|---|---|---|---|
| 182 | aurora | ORD-1010 | duplicate row | same as line 12, dropped |

## Rejected (0)

None.

## Could not decide (28)

- invalid total: 1
- missing or unknown status: 26
- impossible date: 1

| Line | Brand | Order | Problem | Detail |
|---|---|---|---|---|
| 7 | aurora | ORD-1005 | invalid total | '-13600' |
| 12 | aurora | ORD-1010 | missing or unknown status | '' |
| 14 | aurora | ORD-1012 | missing or unknown status | '' |
| 25 | aurora | ORD-1023 | missing or unknown status | '' |
| 34 | aurora | ORD-1032 | missing or unknown status | '' |
| 36 | aurora | ORD-1034 | missing or unknown status | '' |
| 47 | aurora | ORD-1045 | missing or unknown status | '' |
| 48 | aurora | ORD-1046 | missing or unknown status | '' |
| 50 | aurora | ORD-1048 | missing or unknown status | '' |
| 58 | aurora | ORD-1056 | missing or unknown status | '' |
| 72 | bytekart | ORD-1010 | impossible date | '31/11/2026' |
| 76 | bytekart | ORD-1014 | missing or unknown status | '' |
| 77 | bytekart | ORD-1015 | missing or unknown status | '' |
| 82 | bytekart | ORD-1020 | missing or unknown status | '' |
| 83 | bytekart | ORD-1021 | missing or unknown status | '' |
| 94 | bytekart | ORD-1032 | missing or unknown status | '' |
| 96 | bytekart | ORD-1034 | missing or unknown status | '' |
| 98 | bytekart | ORD-1036 | missing or unknown status | '' |
| 109 | bytekart | ORD-1047 | missing or unknown status | '' |
| 111 | bytekart | ORD-1049 | missing or unknown status | '' |
| 130 | greenleaf | ORD-1008 | missing or unknown status | '' |
| 137 | greenleaf | ORD-1015 | missing or unknown status | '' |
| 138 | greenleaf | ORD-1016 | missing or unknown status | '' |
| 152 | greenleaf | ORD-1030 | missing or unknown status | '' |
| 162 | greenleaf | ORD-1040 | missing or unknown status | '' |
| 164 | greenleaf | ORD-1042 | missing or unknown status | '' |
| 166 | greenleaf | ORD-1044 | missing or unknown status | '' |
| 174 | greenleaf | ORD-1052 | missing or unknown status | '' |

## Assumptions and limits

- Slash dates are read as day/month/year. Month-first would put orders such as 07/12/2026 in July, unlike the rest of the export.
- An undecided field is never guessed. An action that depends on it goes to a human.
- The negative total matches the usual unit price with the sign flipped, but it decides how much money moves, so it is not corrected.
- The export has no delivery date, so return and damage-report windows cannot be checked from this data.
