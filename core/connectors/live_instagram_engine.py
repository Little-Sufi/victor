"""Live Instagram Messaging Gateway for VICTOR.

Provides real, production-ready Instagram direct messaging:
- Reading live conversation threads and unread DMs via Instagram Graph API
- Dispatching direct messages to contacts
- Zero-hallucination status introspection with clear setup instructions
"""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional


class LiveInstagramEngine:
    """Manages real Instagram Direct Messaging via Meta Graph API."""

    def __init__(
        self,
        account_id: str | None = None,
        access_token: str | None = None,
        on_message_received: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.account_id = (account_id or os.getenv("INSTAGRAM_ACCOUNT_ID", "")).strip()
        self.access_token = (access_token or os.getenv("INSTAGRAM_ACCESS_TOKEN", "")).strip()
        self.api_version = os.getenv("INSTAGRAM_API_VERSION", "v21.0").strip()
        self.on_message_received = on_message_received

    def is_configured(self) -> bool:
        """Returns True only when valid Instagram Professional Account ID and Token exist."""
        return bool(self.account_id and self.access_token)

    def status(self) -> dict[str, Any]:
        """Returns live Instagram integration status and clear connectivity requirements."""
        configured = self.is_configured()
        masked_token = f"{self.access_token[:6]}...{self.access_token[-4:]}" if len(self.access_token) > 12 else ""
        return {
            "status": "online" if configured else "unconfigured",
            "configured": configured,
            "channel": "Meta Instagram Messaging API",
            "instagram_account_id": self.account_id or "Not set",
            "token": masked_token or "Not configured",
            "requirements": [] if configured else [
                "INSTAGRAM_ACCOUNT_ID (From Meta Business Manager -> Accounts -> Instagram Accounts)",
                "INSTAGRAM_ACCESS_TOKEN (User or System User Token with instagram_manage_messages and pages_manage_metadata)",
            ],
            "setup_guide": (
                "To connect Instagram: 1. Switch Instagram profile to Professional/Creator. "
                "2. Link it to a Facebook Page. 3. Generate token in developers.facebook.com Graph API Explorer."
            ),
        }

    # =========================================================================
    # 1. Thread & Conversation Inspection
    # =========================================================================

    def get_conversations(self, limit: int = 5) -> dict[str, Any]:
        """Fetches active conversation threads from Instagram inbox."""
        if not self.is_configured():
            return {
                "status": "unconfigured",
                "message": (
                    "Instagram engine is unconfigured. To enable real Instagram DMs, set "
                    "INSTAGRAM_ACCOUNT_ID and INSTAGRAM_ACCESS_TOKEN in .env. Victor will not fabricate fake DMs."
                ),
                "threads": [],
            }

        url = f"https://graph.facebook.com/{self.api_version}/{self.account_id}/conversations?fields=id,updated_time,participants,unread_count&limit={limit}"
        req = urllib.request.Request(
            url,
            headers={"Authorization": f"Bearer {self.access_token}"},
            method="GET",
        )

        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                threads = data.get("data", [])
                return {
                    "status": "success",
                    "total_threads": len(threads),
                    "threads": threads,
                    "summary": f"Retrieved {len(threads)} active Instagram conversation threads.",
                }
        except urllib.error.HTTPError as err:
            err_body = err.read().decode("utf-8", errors="ignore")
            return {"status": "error", "message": f"Meta Graph API error ({err.code}): {err_body}", "threads": []}
        except Exception as e:
            return {"status": "error", "message": f"Instagram request error: {e}", "threads": []}

    def get_thread_messages(self, conversation_id: str, limit: int = 10) -> dict[str, Any]:
        """Fetches recent direct messages from a specific conversation thread."""
        if not self.is_configured():
            return {"status": "unconfigured", "message": "Instagram engine is unconfigured.", "messages": []}

        clean_id = conversation_id.strip()
        if not clean_id:
            return {"status": "error", "message": "Conversation ID cannot be empty."}

        url = f"https://graph.facebook.com/{self.api_version}/{clean_id}/messages?fields=id,created_time,from,to,message&limit={limit}"
        req = urllib.request.Request(
            url,
            headers={"Authorization": f"Bearer {self.access_token}"},
            method="GET",
        )

        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                messages = data.get("data", [])
                return {
                    "status": "success",
                    "conversation_id": clean_id,
                    "messages": messages,
                    "summary": f"Retrieved {len(messages)} messages from thread {clean_id}.",
                }
        except Exception as e:
            return {"status": "error", "message": f"Could not fetch thread messages: {e}", "messages": []}

    # =========================================================================
    # 2. Direct Message Dispatch
    # =========================================================================

    def send_direct_message(self, recipient_id: str, message: str) -> dict[str, Any]:
        """Sends a real Instagram Direct Message to an Instagram user scoped ID (IGSID)."""
        if not self.is_configured():
            return {
                "status": "unconfigured",
                "message": "Instagram engine is unconfigured. Set INSTAGRAM_ACCOUNT_ID and token in .env.",
            }

        recip = recipient_id.strip()
        body_text = str(message or "").strip()
        if not recip or not body_text:
            return {"status": "error", "message": "Recipient ID and message text are required."}

        url = f"https://graph.facebook.com/{self.api_version}/{self.account_id}/messages"
        payload = {
            "recipient": {"id": recip},
            "message": {"text": body_text},
        }

        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {self.access_token}",
                "Content-Type": "application/json",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                msg_id = data.get("message_id", "")
                return {
                    "status": "success",
                    "message_id": msg_id,
                    "recipient": recip,
                    "summary": f"Instagram DM successfully delivered to {recip}.",
                }
        except Exception as e:
            return {"status": "error", "message": f"Instagram DM dispatch error: {e}"}
