"""Direct Native REST Connector for Meta Ads (honest unconfigured mode)."""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from typing import Any


def _demo_enabled() -> bool:
    return os.getenv("VICTOR_ALLOW_DEMO_DATA", "").strip() == "1"


class MetaAdsConnector:
    """Interacts with the Meta Graph Marketing API without fabricating live campaign metrics."""

    def __init__(self, access_token: str | None = None, account_id: str | None = None) -> None:
        self.access_token = (
            access_token
            or os.getenv("META_ACCESS_TOKEN")
            or os.getenv("META_ADS_ACCESS_TOKEN")
            or ""
        )
        self.account_id = account_id or os.getenv("META_AD_ACCOUNT_ID") or ""
        self.api_version = "v21.0"
        self.base_url = f"https://graph.facebook.com/{self.api_version}"
        self._paused_ad_sets: set[str] = set()
        self._budget_adjustments: dict[str, int] = {}

    def _request(self, endpoint: str, method: str = "GET", data: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.access_token:
            return {"status": "unconfigured", "configured": False, "error": "META_ACCESS_TOKEN is not configured."}

        clean_endpoint = endpoint.lstrip("/")
        url = f"{self.base_url}/{clean_endpoint}"
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "User-Agent": "VICTOR-MetaAds-Connector/2.0",
        }

        if method.upper() == "GET":
            if data:
                url = f"{url}?{urllib.parse.urlencode(data)}"
            req = urllib.request.Request(url, headers=headers, method="GET")
        else:
            encoded = urllib.parse.urlencode(data or {}).encode("utf-8")
            req = urllib.request.Request(url, data=encoded, headers=headers, method=method.upper())

        with urllib.request.urlopen(req, timeout=12.0) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def get_ad_sets(self, campaign_id: str | None = None) -> list[dict[str, Any]]:
        """Fetch active ad sets from Meta Graph API, returning [] unless configured or demo mode enabled."""
        if self.access_token and self.account_id:
            try:
                target_account = self.account_id if self.account_id.startswith("act_") else f"act_{self.account_id}"
                endpoint = f"{campaign_id}/adsets" if campaign_id else f"{target_account}/adsets"
                params = {
                    "fields": "id,name,status,daily_budget,insights{spend,impressions,clicks,cpc,cpm,actions,purchase_roas}",
                    "effective_status": '["ACTIVE","PAUSED"]',
                    "limit": "25",
                }
                res = self._request(endpoint, method="GET", data=params)
                if "data" in res and isinstance(res["data"], list):
                    result = []
                    for item in res["data"]:
                        insights = (item.get("insights", {}).get("data", [{}]) or [{}])[0]
                        spend = float(insights.get("spend") or 0.0)
                        impressions = int(insights.get("impressions") or 0)
                        clicks = int(insights.get("clicks") or 0)
                        actions = insights.get("actions", []) or []
                        conversions = sum(
                            int(a.get("value", 0))
                            for a in actions
                            if a.get("action_type") in {"purchase", "lead", "complete_registration"}
                        )
                        cpa = round(spend / max(1, conversions), 2) if conversions > 0 else spend
                        purchase_roas = insights.get("purchase_roas", []) or []
                        roas = float(purchase_roas[0].get("value", 0.0)) if purchase_roas else 0.0
                        ad_id = item["id"]
                        result.append({
                            "id": ad_id,
                            "name": item.get("name", f"Ad Set {ad_id}"),
                            "status": item.get("status", "ACTIVE"),
                            "daily_budget_cents": int(item.get("daily_budget") or 0),
                            "spend_7d": spend,
                            "impressions": impressions,
                            "clicks": clicks,
                            "conversions": conversions,
                            "cpa": cpa,
                            "roas": roas,
                        })
                    return result
            except Exception as e:
                print(f"[MetaAdsConnector] Live Graph API request failed: {e}")
                return []

        if not _demo_enabled():
            return []

        return [
            {
                "id": "demo_adset_001",
                "demo": True,
                "name": "Demo Campaign Ad Set",
                "status": "PAUSED" if "demo_adset_001" in self._paused_ad_sets else "ACTIVE",
                "daily_budget_cents": self._budget_adjustments.get("demo_adset_001", 10000),
                "spend_7d": 250.0,
                "impressions": 20000,
                "clicks": 600,
                "conversions": 25,
                "cpa": 10.0,
                "roas": 3.2,
            }
        ]

    def pause_ad_set(self, ad_set_id: str) -> dict[str, Any]:
        """Pause an ad set via Graph API; report honestly when unconfigured or failing."""
        if not self.access_token:
            if _demo_enabled():
                self._paused_ad_sets.add(ad_set_id)
                return {"status": "demo_paused", "demo": True, "ad_set_id": ad_set_id, "new_state": "PAUSED"}
            return {"status": "unconfigured", "configured": False, "error": "META_ACCESS_TOKEN is not configured."}
        try:
            self._request(ad_set_id, method="POST", data={"status": "PAUSED"})
            self._paused_ad_sets.add(ad_set_id)
            return {"status": "success", "ad_set_id": ad_set_id, "new_state": "PAUSED"}
        except Exception as exc:
            return {"status": "error", "ad_set_id": ad_set_id, "error": str(exc)}

    def update_ad_set_budget(self, ad_set_id: str, daily_budget_cents: int) -> dict[str, Any]:
        """Update an ad set daily budget via Graph API; report honestly when unconfigured or failing."""
        if not self.access_token:
            if _demo_enabled():
                self._budget_adjustments[ad_set_id] = int(daily_budget_cents)
                return {
                    "status": "demo_updated",
                    "demo": True,
                    "ad_set_id": ad_set_id,
                    "daily_budget_cents": int(daily_budget_cents),
                }
            return {"status": "unconfigured", "configured": False, "error": "META_ACCESS_TOKEN is not configured."}
        try:
            self._request(ad_set_id, method="POST", data={"daily_budget": str(int(daily_budget_cents))})
            self._budget_adjustments[ad_set_id] = int(daily_budget_cents)
            return {
                "status": "success",
                "ad_set_id": ad_set_id,
                "daily_budget_cents": int(daily_budget_cents),
                "daily_budget_formatted": f"${int(daily_budget_cents) / 100:,.2f}",
            }
        except Exception as exc:
            return {"status": "error", "ad_set_id": ad_set_id, "error": str(exc)}
