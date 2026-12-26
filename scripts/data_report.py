"""Write reports/data_cleaning.md.  Run: python -m scripts.data_report"""
from collections import Counter, defaultdict
from pathlib import Path

from app.data.orders import load_orders

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "FDE data pack" / "fde-data-pack" / "orders.csv"
OUTPUT = ROOT / "reports" / "data_cleaning.md"


def build(path=SOURCE) -> str:
    orders, issues, rows_read = load_orders(path)
    brands = defaultdict(set)
    for tenant, order_id in orders:
        brands[order_id].add(tenant)
    shared = sum(len(t) > 1 for t in brands.values())

    out = ["# Order data cleaning report", "",
           f"- Rows read: {rows_read}",
           f"- Orders loaded: {len(orders)}",
           f"- Loaded with at least one undecided field: "
           f"{sum(bool(o.flags) for o in orders.values())}",
           f"- Order IDs used by more than one brand: {shared} "
           "(orders are keyed by brand and order ID)"]

    for outcome, title in (("fixed", "Fixed"), ("rejected", "Rejected"),
                           ("undecided", "Could not decide")):
        found = [i for i in issues if i.outcome == outcome]
        out += ["", f"## {title} ({len(found)})", ""]
        if not found:
            out.append("None.")
            continue
        out += [f"- {kind}: {n}" for kind, n in Counter(i.kind for i in found).items()]
        # Format-only fixes are counted above; everything else is listed.
        listed = [i for i in found if "format" not in i.kind]
        if listed:
            out += ["", "| Line | Brand | Order | Problem | Detail |",
                    "|---|---|---|---|---|"]
            out += [f"| {i.line} | {i.tenant} | {i.order_id} | {i.kind} | {i.detail} |"
                    for i in listed]

    out += ["", "## Assumptions and limits", "",
            "- Slash dates are read as day/month/year. Month-first would put "
            "orders such as 07/12/2026 in July, unlike the rest of the export.",
            "- An undecided field is never guessed. An action that depends on it "
            "goes to a human.",
            "- The negative total matches the usual unit price with the sign "
            "flipped, but it decides how much money moves, so it is not corrected.",
            "- The export has no delivery date, so return and damage-report "
            "windows cannot be checked from this data.", ""]
    return "\n".join(out)


if __name__ == "__main__":
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(build(), encoding="utf-8")
    print(f"wrote {OUTPUT}")
