"""Business growth & unit-economics analyst skill."""

from __future__ import annotations


def run(
    mrr: float = 10000.0,
    monthly_growth_pct: float = 8.0,
    monthly_burn: float = 6000.0,
    cash_on_hand: float = 60000.0,
    churn_pct: float = 4.0,
    gross_margin_pct: float = 75.0,
) -> dict:
    """Compute ARR, net burn, runway months, net retention proxy, and executive priorities."""
    mrr_v = max(0.0, float(mrr or 0.0))
    burn = max(0.0, float(monthly_burn or 0.0))
    cash = max(0.0, float(cash_on_hand or 0.0))
    growth = float(monthly_growth_pct or 0.0) / 100.0
    churn = max(0.0, float(churn_pct or 0.0)) / 100.0
    margin = max(0.0, min(1.0, float(gross_margin_pct or 75.0) / 100.0))

    gross_profit = mrr_v * margin
    net_burn = burn - gross_profit
    runway_months = round(cash / net_burn, 1) if net_burn > 0 else None
    arr = mrr_v * 12.0
    projected_12m_mrr = mrr_v * ((1.0 + growth - churn) ** 12)

    priorities: list[str] = []
    if runway_months is not None and runway_months < 6:
        priorities.append("URGENT: Runway under 6 months — tighten burn and accelerate collections.")
    if churn >= 0.05:
        priorities.append("Retention focus: churn >= 5%/mo — audit onboarding and top exit reasons.")
    if net_burn <= 0:
        priorities.append("Default alive: gross profit covers operating burn; reinvest selectively in proven acquisition.")
    else:
        priorities.append("Focus on closing the gap between gross profit and monthly burn.")

    return {
        "ok": True,
        "metrics": {
            "mrr": round(mrr_v, 2),
            "arr": round(arr, 2),
            "gross_profit_monthly": round(gross_profit, 2),
            "net_burn_monthly": round(net_burn, 2),
            "runway_months": runway_months,
            "projected_12m_mrr": round(projected_12m_mrr, 2),
        },
        "default_alive": net_burn <= 0,
        "priorities": priorities,
    }
