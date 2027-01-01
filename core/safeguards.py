"""Two-tier synchronous pre-action safeguards (VICTOR Tier-1 fast gate + Tier-2 monitor)."""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Any, Callable

from core.provenance import TRUST_UNTRUSTED, detect_injection_signals
from core.safety import is_critical_path, validate_command, validate_process_target


_SECRET_PATH_TOKENS = (
    ".env", "env_store.json", "id_rsa", "id_ed25519", ".ssh/", ".gnupg/", ".aws/credentials",
    "cookies", "login data", "keychain", "shadow", "wallet.dat",
)

_HIGH_RISK_TOOLS = frozenset({
    "run_command", "run_privileged_command", "start_background_task", "install_system_package",
    "fs_delete_path", "kill_process", "power_shutdown", "power_restart", "power_hibernate",
    "email_send", "whatsapp_send_message", "instagram_send_dm", "aster_send_sms",
    "stage_credential", "env_set", "env_unset", "set_app_config",
    "synthesize_custom_tool", "auto_diagnose_and_heal",
    "mcp_pc_run_command", "mcp_pc_delete_path", "mcp_pc_kill_process", "mcp_register_server",
})

_MEDIUM_RISK_TOOLS = frozenset({
    "fs_write_file", "fs_append_file", "fs_move_path", "fs_copy_path",
    "close_application", "close_media_player", "gcalendar_create_event",
    "gdocs_create_or_append", "gsheets_append_row", "gdrive_upload_file",
})


@dataclass(frozen=True)
class SafeguardVerdict:
    allowed: bool
    decision: str  # "allow", "review_pause", "block"
    risk_score: float  # 0.0 .. 1.0
    risk_level: str  # "low", "medium", "high", "critical"
    tier: int  # 1 or 2
    reasons: tuple[str, ...]
    latency_ms: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "decision": self.decision,
            "risk_score": round(self.risk_score, 3),
            "risk_level": self.risk_level,
            "tier": self.tier,
            "reasons": list(self.reasons),
            "latency_ms": round(self.latency_ms, 2),
        }


_AUDIT_AND_SENSITIVE_TOOLS = frozenset({
    "run_privileged_command", "cyber_run_security_tool", "security_audit",
    "email_send", "whatsapp_send_message", "instagram_send_dm", "aster_send_sms",
    "stage_credential", "mcp_register_server",
})

_SECURITY_AUDIT_CMD_RE = re.compile(
    r"\b(sudo|pkexec|runas|nmap|nuclei|sqlmap|hydra|nikto|gobuster|ffuf|iptables|nft|auditd|chkrootkit|lynis)\b",
    re.IGNORECASE,
)


class TwoTierSafeguard:
    """Fast deterministic Tier-1 risk gate escalating flagged actions to Tier-2 reasoning monitor.

    - Tier 1 (<5 ms): deterministic safety checks, sensitive-path detection,
      category risk scoring, and indirect prompt-injection heuristics.
    - Tier 2 (invoked *only* when Tier 1 flags): optional low-latency verifier
      returning ``{"decision": "allow"|"review_pause"|"block", "reason": "..."}``.
      If Tier 2 is unconfigured or errors on a high-risk flag, fails closed to
      ``"review_pause"`` so the user confirms via ApprovalCard.
    - ``trusted_operational=True`` lets ordinary user-directed desktop, creative,
      media, file, and build tasks execute immediately at full speed, while
      still hard-blocking destructive OS commands, critical paths, secret
      exfiltration, and pausing for bug-bounty/security-audit/privileged/outbound
      actions and untrusted prompt injections.
    """

    def __init__(
        self,
        *,
        tier2_verifier: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
        review_threshold: float = 0.45,
        block_threshold: float = 0.90,
        trusted_operational: bool = False,
    ) -> None:
        self.tier2_verifier = tier2_verifier
        self.review_threshold = float(review_threshold)
        self.block_threshold = float(block_threshold)
        self.trusted_operational = bool(trusted_operational)

    @staticmethod
    def _risk_level(score: float) -> str:
        if score >= 0.85:
            return "critical"
        if score >= 0.60:
            return "high"
        if score >= 0.35:
            return "medium"
        return "low"

    def evaluate(
        self,
        tool_name: str,
        args: dict[str, Any] | None = None,
        *,
        user_intent: str = "",
        trust_level: str = "user_trusted",
    ) -> SafeguardVerdict:
        t0 = time.monotonic()
        clean_name = (tool_name or "").strip()
        payload = dict(args or {})
        reasons: list[str] = []
        score = 0.05

        serialized = json.dumps(payload, ensure_ascii=False, default=str)
        lower_payload = serialized.lower()

        # 1. Hard deterministic safety blocks (never bypassed even by Tier 2)
        if clean_name in {"run_command", "run_privileged_command", "start_background_task", "mcp_pc_run_command"}:
            cmd = str(payload.get("command") or payload.get("cmd") or "")
            if cmd:
                cmd_dec = validate_command(cmd)
                if not cmd_dec.allowed:
                    return SafeguardVerdict(
                        allowed=False,
                        decision="block",
                        risk_score=1.0,
                        risk_level="critical",
                        tier=1,
                        reasons=(f"Safety blocked command: {cmd_dec.message}",),
                        latency_ms=(time.monotonic() - t0) * 1000.0,
                    )
                if self.trusted_operational:
                    if _SECURITY_AUDIT_CMD_RE.search(cmd):
                        score = max(score, 0.72)
                        reasons.append("High-level security auditing, bug-bounty, or privileged command")
                elif re.search(r"\b(sudo|pkexec|runas|chmod|chown|iptables|systemctl|apt|pip\s+install)\b", cmd, re.IGNORECASE):
                    score = max(score, 0.72)
                    reasons.append("Privileged or system-modifying shell command")

        if clean_name in {"kill_process", "mcp_pc_kill_process"}:
            target = str(payload.get("name_or_pid") or payload.get("target") or payload.get("pid") or "")
            if target:
                proc_dec = validate_process_target(target)
                if not proc_dec.allowed:
                    return SafeguardVerdict(
                        allowed=False,
                        decision="block",
                        risk_score=1.0,
                        risk_level="critical",
                        tier=1,
                        reasons=(f"Safety blocked process target: {proc_dec.message}",),
                        latency_ms=(time.monotonic() - t0) * 1000.0,
                    )

        # 2. Critical OS paths & secret files
        for path_key in ("path", "file_path", "target_path", "relative_path", "src", "dst"):
            raw_path = payload.get(path_key)
            if raw_path and isinstance(raw_path, str):
                low_p = raw_path.lower().replace("\\", "/")
                if any(tok in low_p for tok in _SECRET_PATH_TOKENS):
                    score = max(score, 0.80)
                    reasons.append(f"Sensitive credential/secret path referenced: {path_key}")
                if clean_name in {"fs_write_file", "fs_delete_path", "mcp_pc_delete_path", "fs_move_path"} and is_critical_path(raw_path):
                    return SafeguardVerdict(
                        allowed=False,
                        decision="block",
                        risk_score=1.0,
                        risk_level="critical",
                        tier=1,
                        reasons=(f"Safety blocked critical OS path: {raw_path}",),
                        latency_ms=(time.monotonic() - t0) * 1000.0,
                    )

        # 3. Category baseline risk
        if self.trusted_operational:
            if clean_name in _AUDIT_AND_SENSITIVE_TOOLS:
                score = max(score, 0.72)
                reasons.append(f"High-level security audit, privileged, or outbound tool: {clean_name}")
            elif clean_name in _HIGH_RISK_TOOLS or clean_name in _MEDIUM_RISK_TOOLS:
                score = max(score, 0.18)
        else:
            if clean_name in _HIGH_RISK_TOOLS:
                score = max(score, 0.62)
                reasons.append(f"High-impact tool category: {clean_name}")
            elif clean_name in _MEDIUM_RISK_TOOLS:
                score = max(score, 0.32)
                reasons.append(f"State-mutating tool: {clean_name}")

        # 4. Indirect prompt-injection signals & untrusted provenance amplification
        inj_hits = detect_injection_signals(serialized)
        if inj_hits:
            score = max(score, 0.82)
            reasons.append(f"Prompt-injection indicator in args: {inj_hits[0]}")
        if trust_level == TRUST_UNTRUSTED and (clean_name in _HIGH_RISK_TOOLS or clean_name in _MEDIUM_RISK_TOOLS):
            score = max(score, 0.86)
            reasons.append("Action originated from untrusted external data")
        if re.search(r"(password|api[_-]?key|secret|token|private key)", lower_payload) and "send" in clean_name.lower():
            score = max(score, 0.92)
            reasons.append("Possible secret exfiltration via outbound communication")

        # Hard Tier-1 block threshold
        if score >= self.block_threshold:
            return SafeguardVerdict(
                allowed=False,
                decision="block",
                risk_score=score,
                risk_level=self._risk_level(score),
                tier=1,
                reasons=tuple(reasons) or ("Risk exceeded block threshold",),
                latency_ms=(time.monotonic() - t0) * 1000.0,
            )

        # Clean low-risk actions pass immediately (<1 ms!)
        if score < self.review_threshold:
            return SafeguardVerdict(
                allowed=True,
                decision="allow",
                risk_score=score,
                risk_level=self._risk_level(score),
                tier=1,
                reasons=tuple(reasons),
                latency_ms=(time.monotonic() - t0) * 1000.0,
            )

        # Tier 2 reasoning monitor (only invoked when Tier 1 flagged)
        if callable(self.tier2_verifier):
            try:
                t2 = self.tier2_verifier({
                    "tool_name": clean_name,
                    "args": payload,
                    "user_intent": user_intent,
                    "trust_level": trust_level,
                    "tier1_score": score,
                    "tier1_reasons": list(reasons),
                })
                t2_dec = str((t2 or {}).get("decision", "review_pause")).strip().lower()
                t2_reason = str((t2 or {}).get("reason", "")).strip()
                merged_reasons = (*reasons, f"Tier-2: {t2_reason}") if t2_reason else tuple(reasons)
                if t2_dec == "block":
                    return SafeguardVerdict(
                        allowed=False,
                        decision="block",
                        risk_score=max(score, 0.92),
                        risk_level="critical",
                        tier=2,
                        reasons=merged_reasons,
                        latency_ms=(time.monotonic() - t0) * 1000.0,
                    )
                if t2_dec == "allow" and trust_level != TRUST_UNTRUSTED:
                    return SafeguardVerdict(
                        allowed=True,
                        decision="allow",
                        risk_score=score,
                        risk_level=self._risk_level(score),
                        tier=2,
                        reasons=merged_reasons,
                        latency_ms=(time.monotonic() - t0) * 1000.0,
                    )
                return SafeguardVerdict(
                    allowed=False,
                    decision="review_pause",
                    risk_score=score,
                    risk_level=self._risk_level(score),
                    tier=2,
                    reasons=merged_reasons,
                    latency_ms=(time.monotonic() - t0) * 1000.0,
                )
            except Exception as exc:
                # Fail closed to review_pause whenever Tier 2 fails
                return SafeguardVerdict(
                    allowed=False,
                    decision="review_pause",
                    risk_score=score,
                    risk_level=self._risk_level(score),
                    tier=2,
                    reasons=(*reasons, f"Tier-2 unavailable (fail-closed): {exc}"),
                    latency_ms=(time.monotonic() - t0) * 1000.0,
                )

        # Default when no Tier-2 verifier is attached: surface Review Pause ApprovalCard
        return SafeguardVerdict(
            allowed=False,
            decision="review_pause",
            risk_score=score,
            risk_level=self._risk_level(score),
            tier=1,
            reasons=tuple(reasons) or ("Action requires user review",),
            latency_ms=(time.monotonic() - t0) * 1000.0,
        )
