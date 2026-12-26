"""Load and clean the client's order export.

Three outcomes for a problem row:
  fixed      safe to correct automatically
  rejected   not loaded at all
  undecided  loaded, but a flag stops the agent acting on the doubtful field
"""
import csv
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime

TENANTS = {"aurora", "bytekart", "greenleaf"}
STATUSES = {"placed", "packed", "shipped", "delivered", "cancelled"}
PAYMENTS = {"bkash": "bKash", "card": "card", "cod": "COD"}
DATE_FORMATS = {"%Y-%m-%d": "ISO", "%d/%m/%Y": "DD/MM/YYYY",
                "%d %b %Y": "D Mon YYYY"}


@dataclass(frozen=True)
class Order:
    tenant: str
    order_id: str
    phone: str
    item: str
    qty: int
    total_bdt: int | None      # None: amount in the export cannot be trusted
    order_date: date | None    # None: date in the export is impossible
    status: str | None         # None: export has no status
    payment: str
    flags: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Issue:
    outcome: str   # fixed | rejected | undecided
    kind: str
    line: int      # line number in the CSV file
    tenant: str
    order_id: str
    detail: str


def normalise_phone(raw: str) -> str | None:
    """Return +8801XXXXXXXXX, or None if this is not a Bangladeshi mobile."""
    compact = re.sub(r"[\s-]", "", raw)
    match = re.fullmatch(r"(?:\+?88)?(01[3-9]\d{8})", compact)
    return "+88" + match.group(1) if match else None


def parse_date(raw: str) -> tuple[date | None, str | None]:
    for fmt, label in DATE_FORMATS.items():
        try:
            return datetime.strptime(raw.strip(), fmt).date(), label
        except ValueError:
            continue
    return None, None


def load_orders(path) -> tuple[dict[tuple[str, str], Order], list[Issue], int]:
    """Return orders keyed by (tenant, order_id), the issues, and the row count."""
    issues: list[Issue] = []
    candidates: dict[tuple[str, str], list[tuple[int, Order]]] = defaultdict(list)
    rows_read = 0

    with open(path, newline="", encoding="utf-8-sig") as f:
        for line, row in enumerate(csv.DictReader(f), start=2):
            rows_read += 1
            row = {k: (v or "").strip() for k, v in row.items() if k}
            tenant, order_id = row["tenant"].lower(), row["order_id"].upper()

            def note(outcome, kind, detail):
                issues.append(Issue(outcome, kind, line, tenant, order_id, detail))

            phone = normalise_phone(row["phone"])
            qty = int(row["qty"]) if row["qty"].isdecimal() else 0
            payment = PAYMENTS.get(row["payment"].lower())

            # Without these, we cannot say whose order it is or what it is.
            bad = [name for name, ok in (
                ("tenant", tenant in TENANTS),
                ("order_id", re.fullmatch(r"ORD-\d+", order_id)),
                ("phone", phone), ("item", row["item"]),
                ("qty", qty > 0), ("payment", payment)) if not ok]
            if bad:
                note("rejected", "unusable row", "invalid " + ", ".join(bad))
                continue

            flags = set()
            if phone != row["phone"]:
                note("fixed", "phone format", f"{row['phone']} -> {phone}")

            order_date, fmt = parse_date(row["order_date"])
            if order_date is None:
                flags.add("bad_date")
                note("undecided", "impossible date", f"'{row['order_date']}'")
            elif fmt != "ISO":
                note("fixed", f"date format {fmt}",
                     f"{row['order_date']} -> {order_date.isoformat()}")

            total = (int(row["total_bdt"])
                     if re.fullmatch(r"-?\d+", row["total_bdt"]) else None)
            if total is None or total <= 0:
                flags.add("bad_total")
                note("undecided", "invalid total", f"'{row['total_bdt']}'")
                total = None

            status = row["status"].lower() or None
            if status not in STATUSES:
                flags.add("unknown_status")
                note("undecided", "missing or unknown status", f"'{row['status']}'")
                status = None

            candidates[tenant, order_id].append((line, Order(
                tenant, order_id, phone, row["item"], qty, total,
                order_date, status, payment, frozenset(flags))))

    orders = {}
    for key, found in candidates.items():
        first = found[0][1]
        if any(order != first for _, order in found):
            # Picking one would be a guess, so load neither.
            for line, _ in found:
                issues.append(Issue("rejected", "conflicting duplicate", line, *key,
                                    "same brand and order ID, different data"))
            continue
        orders[key] = first
        dropped = {line for line, _ in found[1:]}
        # The kept row already reports these problems; do not count them twice.
        issues = [i for i in issues if i.line not in dropped]
        for line, _ in found[1:]:
            issues.append(Issue("fixed", "duplicate row", line, *key,
                                f"same as line {found[0][0]}, dropped"))

    return orders, issues, rows_read
