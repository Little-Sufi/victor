"""Digital marketing strategist — real unit economics, funnel diagnostics & A/B hooks."""

from __future__ import annotations


def run(
    ad_spend: float = 1000.0,
    impressions: int = 50000,
    clicks: int = 1250,
    conversions: int = 50,
    revenue: float = 4000.0,
    gross_margin_pct: float = 70.0,
    monthly_churn_pct: float = 5.0,
    product: str = "AI Automation Suite",
) -> dict:
    """Compute CTR, CPC, CVR, CPA, ROAS, break-even ROAS, estimated LTV:CAC, and campaign actions."""
    spend = max(0.0, float(ad_spend or 0.0))
    impr = max(0, int(impressions or 0))
    clk = max(0, int(clicks or 0))
    conv = max(0, int(conversions or 0))
    rev = max(0.0, float(revenue or 0.0))
    margin = max(0.01, min(1.0, float(gross_margin_pct or 70.0) / 100.0))
    churn = max(0.005, min(1.0, float(monthly_churn_pct or 5.0) / 100.0))

    ctr = (clk / impr) * 100.0 if impr > 0 else 0.0
    cpc = spend / clk if clk > 0 else 0.0
    cvr = (conv / clk) * 100.0 if clk > 0 else 0.0
    cpa = spend / conv if conv > 0 else 0.0
    roas = rev / spend if spend > 0 else 0.0
    aov = rev / conv if conv > 0 else 0.0
    breakeven_roas = 1.0 / margin
    ltv = (aov * margin) / churn if aov > 0 else 0.0
    ltv_cac = ltv / cpa if cpa > 0 else 0.0

    actions: list[str] = []
    if ctr < 1.0:
        actions.append("Low CTR (<1%): test 3 sharper first-frame creative hooks and headline contrast.")
    if cvr < 2.0:
        actions.append("Low CVR (<2%): simplify landing page above-the-fold CTA, proof, and load speed.")
    if roas < breakeven_roas:
        actions.append(f"Unprofitable ROAS ({roas:.2f}x < {breakeven_roas:.2f}x break-even): pause weakest ad sets after approval.")
    else:
        actions.append(f"Profitable ROAS ({roas:.2f}x >= {breakeven_roas:.2f}x break-even): scale winning creative incrementally (+15-20%).")

    clean_product = (product or "offer").strip()
    hooks = [
        f"Stop wasting hours manually doing {clean_product} — watch it run itself.",
        f"The 3-step workflow behind 2x faster {clean_product} results.",
        f"Most teams miss this bottleneck in {clean_product} (here is the fix).",
    ]
    return {
        "ok": True,
        "product": clean_product,
        "metrics": {
            "ctr_pct": round(ctr, 2),
            "cpc": round(cpc, 2),
            "cvr_pct": round(cvr, 2),
            "cpa": round(cpa, 2),
            "aov": round(aov, 2),
            "roas": round(roas, 2),
            "breakeven_roas": round(breakeven_roas, 2),
            "estimated_ltv": round(ltv, 2),
            "ltv_to_cac": round(ltv_cac, 2),
        },
        "diagnostics": actions,
        "ab_hooks": hooks,
    }
