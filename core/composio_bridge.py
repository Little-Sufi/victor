"""Composio & SaaS Connector Bridge for VICTOR (honest unconfigured mode)."""

from __future__ import annotations

import os
from typing import Any

from core.connectors.meta_ads_connector import MetaAdsConnector
from core.connectors.stripe_connector import StripeConnector


def _demo_enabled() -> bool:
    return os.getenv("VICTOR_ALLOW_DEMO_DATA", "").strip() == "1"


class ComposioBridge:
    """Enterprise integration hub connecting VICTOR to live SaaS connectors."""

    SUPPORTED_APPS = [
        "stripe",
        "meta_ads",
        "quickbooks",
        "gmail",
        "notion",
        "slack",
        "hubspot",
    ]

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key or os.getenv("COMPOSIO_API_KEY", "").strip()
        self.toolset: Any = None
        if self.api_key:
            try:
                from composio import ComposioToolSet
                self.toolset = ComposioToolSet(api_key=self.api_key)
            except Exception as e:
                print(f"[ComposioBridge] Note: ComposioToolSet initialization deferred: {e}")

        self.stripe = StripeConnector()
        self.meta_ads = MetaAdsConnector()

    def list_supported_apps(self) -> list[str]:
        return list(self.SUPPORTED_APPS)

    def execute_action(self, app: str, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        """Dispatch action to live Composio API or native REST connector — never fakes success."""
        app_name = (app or "").strip().lower()
        act_name = (action or "").strip().lower()
        payload = params or {}

        if self.toolset is not None:
            try:
                composio_action_name = f"{app_name.upper()}_{act_name.upper()}"
                res = self.toolset.execute_action(action=composio_action_name, params=payload)
                if isinstance(res, dict) and (res.get("successful") or res.get("status") == "success" or "data" in res):
                    return res
            except Exception as e:
                print(f"[ComposioBridge] Live Composio execution {app}.{action} failed: {e}")

        if app_name == "stripe":
            if "invoice" in act_name and "overdue" in act_name:
                return {"status": "ok", "overdue_invoices": self.stripe.get_overdue_invoices(payload.get("days_overdue", 7))}
            if "invoice" in act_name and ("list" in act_name or "get" in act_name):
                return {"status": "ok", "invoices": self.stripe.list_invoices()}
            if "balance" in act_name:
                return self.stripe.get_balance()
            if "reminder" in act_name or "email" in act_name:
                return self.stripe.send_invoice_reminder(
                    invoice_id=payload.get("invoice_id", ""),
                    email=payload.get("email", ""),
                    subject=payload.get("subject", "Overdue Invoice Notice"),
                    body=payload.get("body", ""),
                )

        if app_name in {"meta_ads", "facebook_ads", "meta"}:
            if "pause" in act_name:
                return self.meta_ads.pause_ad_set(payload.get("ad_set_id") or payload.get("id") or "")
            if "budget" in act_name or "reallocate" in act_name:
                return self.meta_ads.update_ad_set_budget(
                    payload.get("ad_set_id") or payload.get("id") or "",
                    int(payload.get("daily_budget_cents", 0)),
                )
            if "insight" in act_name or "performance" in act_name or "ad_sets" in act_name or "list" in act_name:
                return {"status": "ok", "ad_sets": self.meta_ads.get_ad_sets()}

        if app_name in {"quickbooks", "gmail", "notion", "slack", "hubspot"}:
            if _demo_enabled():
                return {
                    "status": "demo_simulated",
                    "demo": True,
                    "source": app_name,
                    "action": act_name,
                    "payload_preview": {k: str(v)[:80] for k, v in payload.items()},
                }
            return {
                "status": "unconfigured",
                "configured": False,
                "source": app_name,
                "action": act_name,
                "error": f"COMPOSIO_API_KEY is not configured for {app_name}.{act_name}.",
            }

        return {"status": "error", "error": f"App '{app}' or action '{action}' is not configured."}
