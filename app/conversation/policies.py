"""Versioned brand policies, changeable without a redeploy."""
import re
from datetime import date

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from app import config
from app.conversation.actions import DEFAULT_RULES


def _initial_versions(tenant: str) -> list[tuple[date, str]]:
    """Split a policy file into the base text and its dated notice, if any."""
    text = (config.DATA / "policies" / f"{tenant}.md").read_text(encoding="utf-8")
    updated = date.fromisoformat(re.search(r"Updated: (\S+)", text).group(1))
    base, *notice = re.split(r"\n## Notice \((\d{4}-\d{2}-\d{2})\)\n", text)
    versions = [(updated, base.strip())]
    if notice:
        # The notice replaces the return window, so drop the old line.
        kept = "\n".join(l for l in base.splitlines()
                         if not l.startswith("- Returns:"))
        versions.append((date.fromisoformat(notice[0]),
                         f"{kept.strip()}\n{notice[1].strip()}\n"
                         "- Returns: unworn, with tags."))
    return versions


def seed(conn):
    with conn.transaction():
        for tenant in DEFAULT_RULES:
            for number, (effective, body) in enumerate(_initial_versions(tenant), 1):
                conn.execute(
                    "INSERT INTO policies (tenant, version, effective_from, body, "
                    "rules, created_by) VALUES (%s, %s, %s, %s, %s, 'seed') "
                    "ON CONFLICT DO NOTHING",
                    (tenant, number, effective, body, Jsonb(DEFAULT_RULES[tenant])))


def current(conn, tenant: str, on: date) -> dict | None:
    """The newest version already in effect on that date."""
    return conn.cursor(row_factory=dict_row).execute(
        "SELECT * FROM policies WHERE tenant = %s AND effective_from <= %s "
        "ORDER BY effective_from DESC, version DESC LIMIT 1", (tenant, on)).fetchone()


def validate_rules(rules) -> bool:
    statuses = {"placed", "packed", "shipped"}
    if not isinstance(rules, dict) or set(rules) - {"cancel", "address"}:
        return False
    lists = [rules.get("address", [])]
    cancel = rules.get("cancel", {})
    if not isinstance(cancel, dict) or set(cancel) - {"*", "COD", "card", "bKash"}:
        return False
    lists += cancel.values()
    return all(isinstance(v, list) and set(map(str, v)) <= statuses for v in lists)


def add(conn, tenant: str, effective_from: date, body: str, rules: dict,
        author: str) -> int:
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(727002)")
        return conn.execute(
            "INSERT INTO policies (tenant, version, effective_from, body, rules, "
            "created_by) SELECT %s, coalesce(max(version), 0) + 1, %s, %s, %s, %s "
            "FROM policies WHERE tenant = %s RETURNING version",
            (tenant, effective_from, body, Jsonb(rules), author, tenant)).fetchone()[0]
