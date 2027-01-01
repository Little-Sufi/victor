"""Defensive cybersecurity hardening & posture scoring checklist."""

from __future__ import annotations

import math


def run(
    headers: dict | None = None,
    open_ports: list | None = None,
    sample_secret: str = "",
    authorized_scope: bool = True,
) -> dict:
    """Evaluate HTTP security headers, risky open ports, and entropy (defensive/authorized only)."""
    if not authorized_scope:
        return {
            "ok": False,
            "error": "Defensive audit requires confirmed ownership or written authorization for the target.",
        }

    hdrs = {str(k).lower(): str(v) for k, v in (headers or {}).items()}
    recommended = {
        "strict-transport-security": ("MEDIUM", "Enable HSTS with max-age>=31536000; includeSubDomains."),
        "content-security-policy": ("HIGH", "Define a restrictive Content-Security-Policy avoiding unsafe-inline where possible."),
        "x-content-type-options": ("LOW", "Set X-Content-Type-Options: nosniff."),
        "x-frame-options": ("MEDIUM", "Set X-Frame-Options: DENY or frame-ancestors in CSP."),
        "referrer-policy": ("LOW", "Set Referrer-Policy: strict-origin-when-cross-origin."),
    }

    findings: list[dict] = []
    score = 100
    penalties = {"HIGH": 18, "MEDIUM": 10, "LOW": 4}

    if hdrs:
        for key, (sev, fix) in recommended.items():
            if key not in hdrs:
                findings.append({"category": "http_header", "severity": sev, "item": key, "remediation": fix})
                score -= penalties[sev]
        if hdrs.get("access-control-allow-origin", "").strip() == "*":
            findings.append({
                "category": "cors",
                "severity": "MEDIUM",
                "item": "Access-Control-Allow-Origin: *",
                "remediation": "Restrict CORS origins to explicit trusted domains.",
            })
            score -= penalties["MEDIUM"]

    risky_ports = {
        21: ("HIGH", "FTP plaintext — prefer SFTP/SSH."),
        23: ("HIGH", "Telnet plaintext — disable immediately and use SSH."),
        445: ("HIGH", "SMB exposed — bind strictly to private LAN/VPN."),
        3389: ("MEDIUM", "RDP exposed — place behind VPN with MFA."),
        6379: ("HIGH", "Redis exposed — require auth and bind to 127.0.0.1."),
        27017: ("HIGH", "MongoDB exposed — require auth and bind privately."),
    }
    for port in (open_ports or []):
        try:
            p = int(port)
        except (TypeError, ValueError):
            continue
        if p in risky_ports:
            sev, fix = risky_ports[p]
            findings.append({"category": "port", "severity": sev, "item": f"TCP/{p}", "remediation": fix})
            score -= penalties[sev]

    entropy_report = None
    if sample_secret:
        counts: dict[str, int] = {}
        for ch in sample_secret:
            counts[ch] = counts.get(ch, 0) + 1
        n = len(sample_secret)
        ent = -sum((c / n) * math.log2(c / n) for c in counts.values())
        entropy_report = {
            "length": n,
            "shannon_entropy": round(ent, 3),
            "likely_secret_or_strong_token": ent >= 3.8 and n >= 16,
        }

    score = max(0, min(100, score))
    grade = "A" if score >= 90 else ("B" if score >= 75 else ("C" if score >= 60 else "D"))
    return {
        "ok": True,
        "scope": "defensive_authorized",
        "posture_score": score,
        "grade": grade,
        "findings_count": len(findings),
        "findings": findings,
        "entropy": entropy_report,
    }
