"""Direct Native REST Connector for Stripe (honest unconfigured mode; zero fake balances)."""

from __future__ import annotations

import json
import os
import time
import urllib.parse
import urllib.request
from typing import Any


def _demo_enabled() -> bool:
    return os.getenv("VICTOR_ALLOW_DEMO_DATA", "").strip() == "1"


class StripeConnector:
    """Interacts with the Stripe REST API without fabricating live financial data."""

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key or os.getenv("STRIPE_API_KEY") or os.getenv("STRIPE_SECRET_KEY") or ""
        self.base_url = "https://api.stripe.com/v1"

    def _request(self, endpoint: str, method: str = "GET", data: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.api_key:
            return {"status": "unconfigured", "configured": False, "error": "STRIPE_API_KEY is not configured."}

        clean_method = method.upper()
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        encoded: bytes | None = None
        if clean_method == "GET" and data:
            url = f"{url}?{urllib.parse.urlencode(data)}"
        elif data:
            encoded = urllib.parse.urlencode(data).encode("utf-8")

        req = urllib.request.Request(url, data=encoded, method=clean_method)
        req.add_header("Authorization", f"Bearer {self.api_key}")
        req.add_header("User-Agent", "VICTOR-Stripe-Connector/2.0")

        with urllib.request.urlopen(req, timeout=12.0) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def list_invoices(self, status: str = "open", limit: int = 10) -> list[dict[str, Any]]:
        """List customer invoices from Stripe, returning [] unless configured or demo mode enabled."""
        if self.api_key:
            try:
                res = self._request("invoices", method="GET", data={"status": status, "limit": limit})
                if "data" in res:
                    return res["data"]
            except Exception as e:
                print(f"[StripeConnector] Live request failed: {e}")
                return []

        if not _demo_enabled():
            return []

        now = time.time()
        return [
            {
                "id": "demo_in_001",
                "demo": True,
                "customer_name": "Demo Client A",
                "customer_email": "billing@example.com",
                "amount_due": 425000,
                "currency": "usd",
                "status": "open",
                "due_date": now - (14 * 86400),
            },
        ]

    def get_overdue_invoices(self, days_overdue: int = 7) -> list[dict[str, Any]]:
        """Filter invoices overdue by at least ``days_overdue`` days."""
        invoices = self.list_invoices(status="open")
        now = time.time()
        overdue = []
        for inv in invoices:
            due = inv.get("due_date")
            if due:
                diff_days = int((now - due) / 86400)
                if diff_days >= days_overdue:
                    inv_copy = dict(inv)
                    inv_copy["days_overdue"] = diff_days
                    inv_copy["amount_formatted"] = f"${inv.get('amount_due', 0) / 100:,.2f}"
                    overdue.append(inv_copy)
        return overdue

    def send_invoice_reminder(self, invoice_id: str, email: str, subject: str, body: str) -> dict[str, Any]:
        """Stage an invoice reminder draft (does NOT claim sent without a live email dispatch)."""
        return {
            "status": "draft_staged",
            "sent": False,
            "invoice_id": invoice_id,
            "recipient": email,
            "subject": subject,
            "timestamp": time.time(),
            "preview": body[:120],
            "note": "Use the permission-gated email_send tool to actually send this reminder.",
        }

    def get_balance(self) -> dict[str, Any]:
        """Read Stripe account balance honestly."""
        if self.api_key:
            try:
                res = self._request("balance", method="GET")
                if "available" in res:
                    return res
                return {"status": "error", "configured": True, "error": "Unexpected response from Stripe balance endpoint."}
            except Exception as exc:
                return {"status": "error", "configured": True, "error": str(exc)}
        if _demo_enabled():
            return {
                "demo": True,
                "available": [{"amount": 100000, "currency": "usd"}],
                "pending": [{"amount": 0, "currency": "usd"}],
            }
        return {"status": "unconfigured", "configured": False, "error": "STRIPE_API_KEY is not configured."}
