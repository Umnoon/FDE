"""Client for the payment provider. Every answer is one of four outcomes."""
import json
import urllib.error
import urllib.parse
import urllib.request


class NotPaid(Exception):
    """The provider answered that no money moved (429 or 500). Safe to retry."""


class Unknown(Exception):
    """No usable answer. The money may or may not have moved."""


class Refused(Exception):
    """The request itself is wrong. Retrying cannot help."""


class Provider:
    def __init__(self, base_url: str, timeout: float = 5.0):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    def _call(self, request) -> dict:
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                return json.load(response)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500):
                raise NotPaid(f"HTTP {e.code}") from e
            if e.code in (400, 409):
                raise Refused(f"HTTP {e.code}") from e
            raise Unknown(f"HTTP {e.code}") from e
        except (OSError, ValueError) as e:  # timeout, refused, reset, bad JSON
            raise Unknown(type(e).__name__) from e

    def find(self, tenant: str, order_id: str) -> list[dict]:
        query = urllib.parse.urlencode({"tenant": tenant, "order_id": order_id})
        body = self._call(f"{self.base_url}/refunds?{query}")
        if not isinstance(body.get("refunds"), list):
            raise Unknown("unexpected response")
        return body["refunds"]

    def send(self, tenant: str, order_id: str, amount_bdt: int, key: str) -> str:
        """Return the provider's refund ID."""
        body = self._call(urllib.request.Request(
            f"{self.base_url}/refund",
            data=json.dumps({"tenant": tenant, "order_id": order_id,
                             "amount_bdt": amount_bdt}).encode(),
            headers={"Content-Type": "application/json", "Idempotency-Key": key}))
        if not body.get("refund_id"):
            raise Unknown("no refund_id in response")
        return body["refund_id"]
