"""VICTOR Plugin Ecosystem Manager & Auto-Analyze / Auto-Respond Engine.

Distinct from MCP servers:
- MCP Servers expose external tool protocols (stdio/HTTP/SSE) managed by MCPHub.
- App Plugins represent rich application integrations (YouTube, Shopify, Stripe,
  Slack, Notion, GitHub, Meta Ads, etc.) with credential readiness checks
  (never exposing secret values), custom plugin creation, and safe per-plugin
  auto-analyze / auto-respond policies guarded by provenance & TwoTierSafeguard.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from core.provenance import detect_injection_signals, sanitize_event_payload

VALID_POLICIES = ("off", "draft", "auto_safe")

PLUGIN_CATEGORIES: tuple[dict[str, str], ...] = (
    {"id": "media_creator", "label": "Creator & Video"},
    {"id": "business_commerce", "label": "Business & Commerce"},
    {"id": "marketing_social", "label": "Marketing & Social"},
    {"id": "comms_productivity", "label": "Comms & Productivity"},
    {"id": "dev_cloud", "label": "Dev & Cloud"},
    {"id": "data_automation", "label": "Data & Ops"},
)

MCP_PRESET_TEMPLATES: tuple[dict[str, Any], ...] = (
    {"name": "youtube-mcp", "transport": "stdio", "command": "npx", "args": ["-y", "@modelcontextprotocol/server-youtube"], "env_keys": ["YOUTUBE_API_KEY"], "description": "YouTube channel, videos, comments, captions & analytics MCP."},
    {"name": "shopify-mcp", "transport": "stdio", "command": "npx", "args": ["-y", "@modelcontextprotocol/server-shopify"], "env_keys": ["SHOPIFY_STORE_DOMAIN", "SHOPIFY_ADMIN_TOKEN"], "description": "Shopify orders, products, customers & fulfillment MCP."},
    {"name": "playwright-browser", "transport": "stdio", "command": "npx", "args": ["-y", "@playwright/mcp@latest"], "env_keys": [], "description": "Live browser automation & DOM control MCP."},
    {"name": "slack-mcp", "transport": "stdio", "command": "npx", "args": ["-y", "@modelcontextprotocol/server-slack"], "env_keys": ["SLACK_BOT_TOKEN"], "description": "Slack channels, threads, messages & reactions MCP."},
    {"name": "notion-mcp", "transport": "stdio", "command": "npx", "args": ["-y", "@notionhq/notion-mcp-server"], "env_keys": ["NOTION_TOKEN"], "description": "Notion pages, databases, comments & workspace MCP."},
    {"name": "postgres-mcp", "transport": "stdio", "command": "npx", "args": ["-y", "@modelcontextprotocol/server-postgres"], "env_keys": ["POSTGRES_URL"], "description": "PostgreSQL schema inspection & safe read queries MCP."},
    {"name": "fetch-web", "transport": "stdio", "command": "uvx", "args": ["mcp-server-fetch"], "env_keys": [], "description": "Clean HTTP/Markdown webpage fetcher MCP."},
    {"name": "linear-mcp", "transport": "stdio", "command": "npx", "args": ["-y", "@linear/mcp-server"], "env_keys": ["LINEAR_API_KEY"], "description": "Linear issues, projects, sprints & triage MCP."},
)


@dataclass(frozen=True)
class PluginSpec:
    id: str
    name: str
    category: str
    description: str
    capabilities: tuple[str, ...]
    required_env: tuple[str, ...] = ()
    recommended_mcp: str = ""
    auth_mode: str = "api_key"  # api_key | oauth2 | webhook | local
    risk_level: str = "medium"  # low | medium | high
    default_policy: str = "draft"


BUILTIN_PLUGINS: tuple[PluginSpec, ...] = (
    # Creator & Video (7)
    PluginSpec("youtube", "YouTube", "media_creator", "Manage videos, playlists, comments, captions, titles, SEO tags & channel analytics.", ("videos.manage", "comments.analyze", "captions.upload", "analytics.read"), ("YOUTUBE_API_KEY",), "youtube-mcp", "oauth2", "medium"),
    PluginSpec("youtube_studio_local", "FFmpeg Video Studio", "media_creator", "Local timeline editing, transcoding, captions burn-in, loudness leveling & shorts clipping.", ("video.edit", "video.transcode", "captions.burn", "audio.normalize"), (), "", "local", "low"),
    PluginSpec("tiktok", "TikTok", "media_creator", "Schedule clips, inspect video metrics, draft replies to comments & manage hooks.", ("clips.schedule", "comments.draft", "analytics.read"), ("TIKTOK_ACCESS_TOKEN",), "", "oauth2", "medium"),
    PluginSpec("twitch", "Twitch", "media_creator", "Monitor stream status, chat events, clips & moderation alerts.", ("stream.status", "chat.analyze", "clips.manage"), ("TWITCH_CLIENT_ID", "TWITCH_ACCESS_TOKEN"), "", "oauth2", "medium"),
    PluginSpec("spotify", "Spotify", "media_creator", "Control playback, discover playlists, manage podcast drafts & audio queues.", ("playback.control", "playlists.manage"), ("SPOTIFY_ACCESS_TOKEN",), "", "oauth2", "low"),
    PluginSpec("canva", "Canva", "media_creator", "Generate thumbnail layouts, social templates & campaign brand assets.", ("designs.create", "templates.export"), ("CANVA_ACCESS_TOKEN",), "", "oauth2", "low"),
    PluginSpec("figma", "Figma", "media_creator", "Inspect design systems, export UI specs, comments & component tokens.", ("files.read", "comments.analyze", "assets.export"), ("FIGMA_ACCESS_TOKEN",), "", "api_key", "low"),

    # Business & Commerce (7)
    PluginSpec("shopify", "Shopify", "business_commerce", "Automate products, inventory, orders, customer inquiries, fulfillment & abandoned-cart drafts.", ("orders.manage", "products.sync", "inventory.watch", "customers.draft"), ("SHOPIFY_STORE_DOMAIN", "SHOPIFY_ADMIN_TOKEN"), "shopify-mcp", "api_key", "high"),
    PluginSpec("stripe", "Stripe", "business_commerce", "Track invoices, overdue follow-ups, payouts, subscriptions & dispute alerts.", ("invoices.list", "balance.read", "reminders.draft"), ("STRIPE_API_KEY",), "", "api_key", "high"),
    PluginSpec("woocommerce", "WooCommerce", "business_commerce", "Manage WordPress store orders, SKUs, coupons & stock alerts.", ("orders.read", "products.update", "coupons.draft"), ("WOO_STORE_URL", "WOO_CONSUMER_KEY", "WOO_CONSUMER_SECRET"), "", "api_key", "high"),
    PluginSpec("quickbooks", "QuickBooks", "business_commerce", "Sync invoices, expenses, P&L snapshots & overdue reminders.", ("invoices.sync", "expenses.categorize", "reports.read"), ("QUICKBOOKS_ACCESS_TOKEN",), "", "oauth2", "high"),
    PluginSpec("paypal", "PayPal", "business_commerce", "Monitor transactions, invoices & dispute alerts with approval gating.", ("transactions.read", "invoices.draft"), ("PAYPAL_CLIENT_ID", "PAYPAL_CLIENT_SECRET"), "", "oauth2", "high"),
    PluginSpec("hubspot", "HubSpot CRM", "business_commerce", "Manage contacts, pipelines, deal stages & follow-up email drafts.", ("contacts.sync", "deals.update", "sequences.draft"), ("HUBSPOT_ACCESS_TOKEN",), "", "api_key", "medium"),
    PluginSpec("amazon_seller", "Amazon Seller", "business_commerce", "Watch listings, buy-box price shifts, inventory alerts & buyer messages.", ("inventory.watch", "orders.read", "messages.draft"), ("AMAZON_SP_API_TOKEN",), "", "oauth2", "high"),

    # Marketing & Social (7)
    PluginSpec("meta_ads", "Meta Ads", "marketing_social", "Analyze ROAS/CPA/CTR, flag underperformers & propose budget adjustments (approval-gated).", ("campaigns.analyze", "budgets.propose", "adsets.pause"), ("META_ACCESS_TOKEN", "META_AD_ACCOUNT_ID"), "", "api_key", "high"),
    PluginSpec("google_ads", "Google Ads", "marketing_social", "Inspect search/display performance, negative keywords & bidding suggestions.", ("campaigns.analyze", "keywords.suggest"), ("GOOGLE_ADS_DEVELOPER_TOKEN",), "", "oauth2", "high"),
    PluginSpec("instagram", "Instagram", "marketing_social", "Draft post captions, triage DMs/comments & monitor engagement insights.", ("dms.analyze", "comments.draft", "posts.schedule"), ("INSTAGRAM_ACCESS_TOKEN",), "", "oauth2", "medium"),
    PluginSpec("linkedin", "LinkedIn", "marketing_social", "Draft B2B posts, organize outreach pipelines & summarize inbound messages.", ("posts.draft", "messages.triage"), ("LINKEDIN_ACCESS_TOKEN",), "", "oauth2", "medium"),
    PluginSpec("x_twitter", "X / Twitter", "marketing_social", "Monitor mentions, draft threads & triage audience replies.", ("mentions.analyze", "threads.draft"), ("X_BEARER_TOKEN",), "", "api_key", "medium"),
    PluginSpec("mailchimp", "Mailchimp", "marketing_social", "Build audience segments, A/B subject tests & campaign performance briefs.", ("lists.read", "campaigns.draft", "analytics.read"), ("MAILCHIMP_API_KEY",), "", "api_key", "medium"),
    PluginSpec("wordpress", "WordPress", "marketing_social", "Draft SEO articles, manage media uploads & review comment moderation queues.", ("posts.draft", "seo.audit", "comments.triage"), ("WORDPRESS_SITE_URL", "WORDPRESS_APP_PASSWORD"), "", "api_key", "medium"),

    # Comms & Productivity (8)
    PluginSpec("gmail", "Gmail / Email", "comms_productivity", "Triage unread mail, detect urgency, summarize threads & draft smart replies.", ("inbox.triage", "threads.summarize", "replies.draft"), ("EMAIL_ADDRESS", "EMAIL_APP_PASSWORD"), "", "api_key", "medium"),
    PluginSpec("google_workspace", "Google Workspace", "comms_productivity", "Coordinate Drive files, Calendar schedules, Docs drafts & Sheets ledgers.", ("drive.search", "calendar.manage", "docs.draft", "sheets.append"), ("GOOGLE_WORKSPACE_TOKEN",), "gdrive", "oauth2", "medium"),
    PluginSpec("slack", "Slack", "comms_productivity", "Monitor channels, summarize threads, triage mentions & draft responses.", ("channels.read", "threads.summarize", "messages.draft"), ("SLACK_BOT_TOKEN",), "slack-mcp", "oauth2", "medium"),
    PluginSpec("discord", "Discord", "comms_productivity", "Moderate servers, summarize community feedback & draft support responses.", ("messages.triage", "alerts.post"), ("DISCORD_BOT_TOKEN",), "", "api_key", "medium"),
    PluginSpec("telegram", "Telegram", "comms_productivity", "Two-way remote companion commands, alerts & approval notifications.", ("bot.commands", "alerts.send"), ("TELEGRAM_BOT_TOKEN",), "", "api_key", "medium"),
    PluginSpec("whatsapp", "WhatsApp", "comms_productivity", "Triage customer/personal messages and stage contextual replies safely.", ("messages.read", "replies.draft"), ("WHATSAPP_ACCESS_TOKEN",), "", "api_key", "medium"),
    PluginSpec("notion", "Notion", "comms_productivity", "Sync meeting notes, SOP databases, tasks & project dashboards.", ("pages.create", "databases.query", "comments.draft"), ("NOTION_TOKEN",), "notion-mcp", "api_key", "low"),
    PluginSpec("airtable", "Airtable", "comms_productivity", "Automate CRM/content bases, record lookups & structured workflows.", ("records.query", "records.upsert"), ("AIRTABLE_API_KEY",), "", "api_key", "low"),

    # Dev & Cloud (6)
    PluginSpec("github", "GitHub", "dev_cloud", "Inspect repos, triage issues/PRs, debug CI logs & draft review comments.", ("repos.read", "issues.triage", "prs.review", "ci.logs"), ("GITHUB_PERSONAL_ACCESS_TOKEN",), "github", "api_key", "medium"),
    PluginSpec("linear", "Linear", "dev_cloud", "Triage bug reports, create roadmap issues & track cycle velocity.", ("issues.manage", "cycles.read"), ("LINEAR_API_KEY",), "linear-mcp", "api_key", "low"),
    PluginSpec("jira", "Jira", "dev_cloud", "Sync sprint tickets, summarize blockers & draft status updates.", ("tickets.query", "tickets.draft"), ("JIRA_API_TOKEN", "JIRA_BASE_URL"), "", "api_key", "low"),
    PluginSpec("cloudflare", "Cloudflare", "dev_cloud", "Audit DNS records, WAF posture, cache rules & worker analytics.", ("dns.read", "security.audit", "workers.status"), ("CLOUDFLARE_API_TOKEN",), "", "api_key", "high"),
    PluginSpec("vercel", "Vercel", "dev_cloud", "Inspect deployments, build logs & preview URLs across projects.", ("deployments.read", "logs.tail"), ("VERCEL_TOKEN",), "", "api_key", "medium"),
    PluginSpec("docker_host", "Docker Engine", "dev_cloud", "Inspect local containers, logs, resource usage & safe compose checks.", ("containers.list", "logs.read", "health.check"), (), "", "local", "medium"),

    # Data & Ops (8)
    PluginSpec("brave_search", "Brave Search", "data_automation", "Live web, news & technical documentation search.", ("web.search", "news.search"), ("BRAVE_API_KEY",), "brave-search", "api_key", "low"),
    PluginSpec("postgresql", "PostgreSQL", "data_automation", "Inspect schemas, analyze read-only SQL queries & operational metrics.", ("schema.inspect", "sql.read"), ("POSTGRES_URL",), "postgres-mcp", "api_key", "medium"),
    PluginSpec("home_assistant", "Home Assistant", "data_automation", "Orchestrate local smart-home devices, presence scenes & sensor alerts.", ("devices.control", "scenes.run"), ("HOME_ASSISTANT_URL", "HOME_ASSISTANT_TOKEN"), "", "api_key", "medium"),
    PluginSpec("victor_mobile", "VICTOR Android Bridge", "data_automation", "Connect directly to the Android phone MCP JSON-RPC 2.0 server for full 12-tool mobile device control.", ("mobile.command", "mobile.telemetry", "mobile.ui_tree", "mobile.tap", "mobile.notifications", "mobile.apps"), (), "victor-mobile", "local", "low"),
    PluginSpec("n8n", "n8n Automation", "data_automation", "Trigger self-hosted workflows, inspect execution logs & chain multi-app automations.", ("workflows.trigger", "executions.read"), ("N8N_API_URL", "N8N_API_KEY"), "", "api_key", "medium"),
    PluginSpec("zapier", "Zapier", "data_automation", "Trigger cloud zaps and sync webhooks across thousands of SaaS apps.", ("webhooks.trigger", "zaps.list"), ("ZAPIER_NLA_API_KEY",), "", "api_key", "medium"),
    PluginSpec("firecrawl", "Firecrawl", "data_automation", "Crawl, scrape & convert dynamic websites into clean structured markdown.", ("web.crawl", "web.extract"), ("FIRECRAWL_API_KEY",), "fetch", "api_key", "low"),
    PluginSpec("sequential_thinking", "Sequential Thinking", "data_automation", "Multi-step structured reasoning & verification chains for complex tasks.", ("reasoning.plan", "reasoning.verify"), (), "sequential-thinking", "local", "low"),

    # Additional Creator & Video (2)
    PluginSpec("elevenlabs", "ElevenLabs", "media_creator", "Optional ultra-expressive voice synthesis, sound effects & voice cloning hooks.", ("audio.synthesize", "sfx.generate"), ("ELEVENLABS_API_KEY",), "", "api_key", "low"),
    PluginSpec("adobe_premiere", "Adobe Premiere Pro", "media_creator", "Automate local project timelines, sequences, markers & media export queues.", ("timeline.edit", "markers.add", "export.queue"), (), "", "local", "low"),

    # Additional Comms & Productivity (7)
    PluginSpec("obsidian", "Obsidian Vault", "comms_productivity", "Read, search, link & append markdown notes inside local knowledge vaults.", ("notes.search", "notes.create", "notes.link"), (), "filesystem", "local", "low"),
    PluginSpec("asana", "Asana", "comms_productivity", "Manage projects, tasks, due dates & team status digests.", ("tasks.list", "tasks.create", "status.draft"), ("ASANA_ACCESS_TOKEN",), "", "api_key", "low"),
    PluginSpec("trello", "Trello", "comms_productivity", "Organize boards, lists, cards & checklist automations.", ("boards.read", "cards.manage"), ("TRELLO_API_KEY", "TRELLO_TOKEN"), "", "api_key", "low"),
    PluginSpec("clickup", "ClickUp", "comms_productivity", "Track sprints, docs, goals & automated task assignments.", ("tasks.manage", "sprints.read"), ("CLICKUP_API_KEY",), "", "api_key", "low"),
    PluginSpec("dropbox", "Dropbox", "comms_productivity", "Search, organize, share & back up cloud workspace files.", ("files.search", "files.upload"), ("DROPBOX_ACCESS_TOKEN",), "", "oauth2", "medium"),
    PluginSpec("zendesk", "Zendesk", "comms_productivity", "Triage support tickets, classify sentiment & draft customer replies.", ("tickets.triage", "replies.draft"), ("ZENDESK_SUBDOMAIN", "ZENDESK_API_TOKEN"), "", "api_key", "medium"),
    PluginSpec("salesforce", "Salesforce", "comms_productivity", "Query leads, opportunities, accounts & stage executive follow-ups.", ("crm.query", "deals.draft"), ("SALESFORCE_INSTANCE_URL", "SALESFORCE_ACCESS_TOKEN"), "", "oauth2", "high"),

    # Additional Dev & Cloud (8)
    PluginSpec("playwright", "Playwright Browser", "dev_cloud", "Headless & headed live browser automation, DOM inspection & screenshot capture.", ("browser.navigate", "browser.click", "browser.type", "browser.screenshot"), (), "playwright", "local", "medium"),
    PluginSpec("gitlab", "GitLab", "dev_cloud", "Manage repositories, merge requests, pipelines & issue triage.", ("repos.read", "mrs.review", "ci.logs"), ("GITLAB_PERSONAL_ACCESS_TOKEN",), "gitlab", "api_key", "medium"),
    PluginSpec("supabase", "Supabase", "dev_cloud", "Inspect Postgres schemas, Edge Functions, auth users & storage buckets.", ("db.query", "functions.list", "logs.read"), ("SUPABASE_ACCESS_TOKEN",), "supabase", "api_key", "high"),
    PluginSpec("sentry", "Sentry", "dev_cloud", "Monitor production crashes, stack traces, regressions & error spikes.", ("issues.list", "events.analyze"), ("SENTRY_AUTH_TOKEN",), "sentry", "api_key", "medium"),
    PluginSpec("aws", "AWS Cloud", "dev_cloud", "Audit EC2/S3/Lambda/IAM posture & monitor cloud billing alerts.", ("resources.list", "billing.read", "security.audit"), ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"), "", "api_key", "high"),
    PluginSpec("gcp", "Google Cloud", "dev_cloud", "Inspect Cloud Run services, Firestore, logs & IAM posture.", ("services.list", "logs.read", "security.audit"), ("GOOGLE_APPLICATION_CREDENTIALS",), "", "oauth2", "high"),
    PluginSpec("netlify", "Netlify", "dev_cloud", "Track site deploys, build logs & preview branches.", ("deploys.list", "logs.read"), ("NETLIFY_AUTH_TOKEN",), "", "api_key", "medium"),
    PluginSpec("mongodb", "MongoDB", "dev_cloud", "Inspect collections, indexes & run read-only aggregation queries.", ("collections.list", "docs.find"), ("MONGODB_URI",), "", "api_key", "medium"),
)

_HIGH_RISK_EVENT_KEYWORDS = (
    "refund", "chargeback", "cancel order", "delete account", "delete", "wire transfer",
    "payment", "password reset", "api key", "secret", "admin", "grant access", "budget",
    "publish live", "ship immediately", "discount code", "sudo", "firewall",
)

_URGENT_KEYWORDS = ("urgent", "asap", "broken", "down", "error", "outage", "fraud", "failed", "complaint", "refund")
_POSITIVE_KEYWORDS = ("love", "awesome", "great", "thanks", "thank you", "amazing", "subscribed", "helpful")
_SPAM_KEYWORDS = ("free crypto", "giveaway", "click my bio", "dm for promo", "casino", "guaranteed profit")


class PluginManager:
    """Manages VICTOR's curated + custom app plugins and persistent state (zero secret leakage)."""

    def __init__(self, state_path: str | Path | None = None) -> None:
        root = Path(__file__).resolve().parent.parent
        self.state_path = Path(state_path) if state_path else (root / "data" / "plugins_state.json")
        self._lock = threading.RLock()
        self._builtin_map = {p.id: p for p in BUILTIN_PLUGINS}
        self._cat_labels = {c["id"]: c["label"] for c in PLUGIN_CATEGORIES}
        self._state: dict[str, Any] = {
            "auto_analyze_enabled": True,
            "plugins": {},
            "custom_plugins": {},
            "events": [],
        }
        self._load()

    def _load(self) -> None:
        if not self.state_path.exists():
            return
        try:
            loaded = json.loads(self.state_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self._state["auto_analyze_enabled"] = bool(loaded.get("auto_analyze_enabled", True))
                if isinstance(loaded.get("plugins"), dict):
                    self._state["plugins"] = loaded["plugins"]
                if isinstance(loaded.get("custom_plugins"), dict):
                    self._state["custom_plugins"] = loaded["custom_plugins"]
                if isinstance(loaded.get("events"), list):
                    self._state["events"] = loaded["events"][-50:]
        except Exception:
            pass

    def _save(self) -> None:
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._state, indent=2), encoding="utf-8")
        os.replace(tmp, self.state_path)

    def _is_env_configured(self, env_keys: tuple[str, ...] | list[str], auth_mode: str) -> tuple[bool, list[str]]:
        if auth_mode == "local" or not env_keys:
            return True, []
        missing = [k for k in env_keys if not os.getenv(k, "").strip()]
        return len(missing) == 0, missing

    def _to_card(self, spec: PluginSpec, *, is_custom: bool = False, extra_url: str = "") -> dict[str, Any]:
        cfg = self._state["plugins"].get(spec.id, {})
        enabled = bool(cfg.get("enabled", spec.auth_mode == "local"))
        policy = str(cfg.get("auto_policy", spec.default_policy))
        if policy not in VALID_POLICIES:
            policy = "draft"
        configured, missing_env = self._is_env_configured(spec.required_env, spec.auth_mode)
        status = "local_ready" if spec.auth_mode == "local" else ("connected" if configured else "needs_key")
        return {
            "id": spec.id,
            "name": spec.name,
            "category": spec.category,
            "category_label": self._cat_labels.get(spec.category, "Custom"),
            "description": spec.description,
            "capabilities": list(spec.capabilities),
            "required_env": list(spec.required_env),
            "missing_env": missing_env,
            "recommended_mcp": spec.recommended_mcp,
            "auth_mode": spec.auth_mode,
            "risk_level": spec.risk_level,
            "enabled": enabled,
            "auto_policy": policy,
            "configured": configured,
            "status": status,
            "custom": is_custom,
            "endpoint_url": extra_url,
        }

    def list_categories(self) -> list[dict[str, str]]:
        return list(PLUGIN_CATEGORIES)

    def list_mcp_templates(self) -> list[dict[str, Any]]:
        return [dict(t) for t in MCP_PRESET_TEMPLATES]

    def list_plugins(self, category: str = "", query: str = "") -> list[dict[str, Any]]:
        with self._lock:
            cards: list[dict[str, Any]] = [self._to_card(spec) for spec in BUILTIN_PLUGINS]
            for cid, cdata in self._state["custom_plugins"].items():
                spec = PluginSpec(
                    id=cid,
                    name=str(cdata.get("name", cid)),
                    category=str(cdata.get("category", "data_automation")),
                    description=str(cdata.get("description", "Custom app plugin")),
                    capabilities=tuple(cdata.get("capabilities", ["webhook.trigger", "events.analyze"])),
                    required_env=tuple(cdata.get("required_env", ())),
                    recommended_mcp=str(cdata.get("recommended_mcp", "")),
                    auth_mode=str(cdata.get("auth_mode", "webhook")),
                    risk_level=str(cdata.get("risk_level", "medium")),
                    default_policy=str(cdata.get("default_policy", "draft")),
                )
                cards.append(self._to_card(spec, is_custom=True, extra_url=str(cdata.get("endpoint_url", ""))))

        cat = (category or "").strip().lower()
        q = (query or "").strip().lower()
        out = []
        for card in cards:
            if cat and cat != "all" and card["category"] != cat:
                continue
            if q:
                hay = f"{card['name']} {card['description']} {card['category_label']} {' '.join(card['capabilities'])}".lower()
                if q not in hay:
                    continue
            out.append(card)
        return out

    def get_plugin(self, plugin_id: str) -> dict[str, Any] | None:
        pid = (plugin_id or "").strip().lower()
        for card in self.list_plugins():
            if card["id"] == pid:
                return card
        return None

    def set_plugin_enabled(self, plugin_id: str, enabled: bool) -> dict[str, Any]:
        pid = (plugin_id or "").strip().lower()
        if pid not in self._builtin_map and pid not in self._state["custom_plugins"]:
            return {"ok": False, "error": f"Unknown plugin '{plugin_id}'."}
        with self._lock:
            entry = self._state["plugins"].setdefault(pid, {})
            entry["enabled"] = bool(enabled)
            self._save()
        return {"ok": True, "plugin_id": pid, "enabled": bool(enabled)}

    def set_plugin_policy(self, plugin_id: str, policy: str) -> dict[str, Any]:
        pid = (plugin_id or "").strip().lower()
        pol = (policy or "draft").strip().lower()
        if pol not in VALID_POLICIES:
            return {"ok": False, "error": f"Invalid policy '{policy}'. Use one of {VALID_POLICIES}."}
        if pid not in self._builtin_map and pid not in self._state["custom_plugins"]:
            return {"ok": False, "error": f"Unknown plugin '{plugin_id}'."}
        with self._lock:
            entry = self._state["plugins"].setdefault(pid, {})
            entry["auto_policy"] = pol
            self._save()
        return {"ok": True, "plugin_id": pid, "auto_policy": pol}

    def set_global_auto_analyze(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self._state["auto_analyze_enabled"] = bool(enabled)
            self._save()
        return {"ok": True, "auto_analyze_enabled": bool(enabled)}

    def add_custom_plugin(
        self,
        name: str,
        category: str = "data_automation",
        description: str = "",
        endpoint_url: str = "",
        required_env: list[str] | None = None,
        auto_policy: str = "draft",
    ) -> dict[str, Any]:
        clean_name = (name or "").strip()
        slug = re.sub(r"[^a-z0-9_]", "_", clean_name.lower()).strip("_")
        if not slug:
            return {"ok": False, "error": "Plugin name is required."}
        if slug in self._builtin_map:
            return {"ok": False, "error": f"'{slug}' conflicts with a built-in plugin."}
        clean_url = (endpoint_url or "").strip()
        if clean_url and not clean_url.startswith(("http://", "https://")):
            return {"ok": False, "error": "Endpoint URL must start with http:// or https://."}
        pol = auto_policy if auto_policy in VALID_POLICIES else "draft"
        cat = category if category in self._cat_labels else "data_automation"
        env_clean = [
            k.strip().upper()
            for k in (required_env or [])
            if re.match(r"^[A-Z_][A-Z0-9_]*$", k.strip().upper())
        ]
        with self._lock:
            self._state["custom_plugins"][slug] = {
                "name": clean_name,
                "category": cat,
                "description": (description or "Custom user-connected plugin.").strip(),
                "endpoint_url": clean_url,
                "required_env": env_clean,
                "auth_mode": "api_key" if env_clean else "webhook",
                "default_policy": pol,
                "risk_level": "medium",
            }
            self._state["plugins"][slug] = {"enabled": True, "auto_policy": pol}
            self._save()
        return {"ok": True, "plugin": self.get_plugin(slug)}

    def remove_custom_plugin(self, plugin_id: str) -> dict[str, Any]:
        pid = (plugin_id or "").strip().lower()
        with self._lock:
            if pid not in self._state["custom_plugins"]:
                return {"ok": False, "error": f"Custom plugin '{plugin_id}' not found."}
            del self._state["custom_plugins"][pid]
            self._state["plugins"].pop(pid, None)
            self._save()
        return {"ok": True, "removed": pid}

    def record_event(self, event: dict[str, Any]) -> None:
        with self._lock:
            self._state["events"].append(event)
            self._state["events"] = self._state["events"][-50:]
            self._save()

    def recent_events(self, limit: int = 15) -> list[dict[str, Any]]:
        with self._lock:
            return list(reversed(self._state["events"][-max(1, limit):]))

    def snapshot(self) -> dict[str, Any]:
        plugins = self.list_plugins()
        return {
            "total": len(plugins),
            "enabled_count": sum(1 for p in plugins if p["enabled"]),
            "connected_count": sum(1 for p in plugins if p["configured"]),
            "auto_analyze_enabled": bool(self._state["auto_analyze_enabled"]),
            "categories": self.list_categories(),
            "mcp_templates": self.list_mcp_templates(),
            "plugins": plugins,
            "recent_events": self.recent_events(12),
        }


class AutoResponseEngine:
    """Safely auto-analyzes incoming plugin events & routes Draft / Auto-Safe / Approval / Quarantine."""

    def __init__(self, plugin_manager: PluginManager, safeguard: Any = None) -> None:
        self.plugins = plugin_manager
        self.safeguard = safeguard

    def analyze_and_respond(
        self,
        plugin_id: str,
        event_type: str,
        content: str,
        sender: str = "",
        auto_rules: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        """Sanitize untrusted input, analyze intent/sentiment/risk, and choose a safe response action."""
        plugin = self.plugins.get_plugin(plugin_id)
        if plugin is None:
            return {"ok": False, "error": f"Unknown plugin '{plugin_id}'."}

        raw_text = str(content or "").strip()
        sanitized = sanitize_event_payload(f"plugin:{plugin['id']}", {"sender": sender, "event_type": event_type, "content": raw_text})
        signals = detect_injection_signals(raw_text)
        low = raw_text.lower()

        # Intent & sentiment analysis
        if any(k in low for k in _SPAM_KEYWORDS):
            intent, sentiment = "spam_or_noise", "neutral"
        elif any(k in low for k in _URGENT_KEYWORDS):
            intent, sentiment = "urgent_issue", "urgent_negative"
        elif "?" in raw_text or re.search(r"\b(how|price|when|where|can you|help|support)\b", low):
            intent, sentiment = "question", "neutral"
        elif any(k in low for k in _POSITIVE_KEYWORDS):
            intent, sentiment = "positive_feedback", "positive"
        else:
            intent, sentiment = "general", "neutral"

        high_risk = any(k in low for k in _HIGH_RISK_EVENT_KEYWORDS) or plugin["risk_level"] == "high" and intent == "urgent_issue"
        policy = plugin["auto_policy"]
        global_on = bool(self.plugins._state.get("auto_analyze_enabled", True))

        # Check optional TwoTierSafeguard before any auto-action
        sg_decision = None
        if self.safeguard is not None and policy == "auto_safe" and not high_risk and not signals:
            sg_res = self.safeguard.evaluate(
                "plugin_auto_respond",
                {"plugin": plugin["id"], "event_type": event_type, "sender": sender, "content": raw_text[:400]},
            )
            sg_decision = getattr(sg_res, "decision", None)

        # Generate contextual reply draft
        draft_reply = self._draft_reply(plugin["name"], intent, sender, auto_rules, low)

        if signals:
            decision = "quarantined_injection"
            requires_approval = True
            executed = False
            reason = f"Blocked indirect prompt-injection signal(s): {', '.join(signals[:3])}"
        elif not global_on or not plugin["enabled"] or policy == "off":
            decision = "logged_only"
            requires_approval = False
            executed = False
            reason = "Auto-analysis disabled for this plugin or globally."
        elif high_risk or sg_decision in {"block", "review_pause"}:
            decision = "approval_required"
            requires_approval = True
            executed = False
            reason = "High-impact request detected (payment, refund, account, delete, or security); paused for Review Pause."
        elif policy == "auto_safe" and intent in {"positive_feedback", "spam_or_noise"}:
            decision = "auto_responded_safe"
            requires_approval = False
            executed = True
            reason = (
                "Spam triaged & skipped automatically."
                if intent == "spam_or_noise"
                else "Low-risk routine feedback auto-acknowledged safely."
            )
        else:
            decision = "draft_created"
            requires_approval = True
            executed = False
            reason = f"Analyzed {intent} ({sentiment}); draft prepared for one-click approval."

        record = {
            "id": f"evt_{int(time.time() * 1000)}",
            "ts": time.strftime("%H:%M:%S"),
            "plugin_id": plugin["id"],
            "plugin_name": plugin["name"],
            "event_type": (event_type or "message").strip(),
            "sender": (sender or "unknown")[:64],
            "intent": intent,
            "sentiment": sentiment,
            "high_risk": high_risk,
            "injection_signals": list(signals),
            "policy": policy,
            "decision": decision,
            "requires_approval": requires_approval,
            "auto_executed": executed,
            "draft_reply": draft_reply,
            "reason": reason,
            "preview": raw_text[:120],
            "trust_level": sanitized.get("trust_level", "untrusted"),
        }
        self.plugins.record_event(record)
        return {"ok": True, **record}

    @staticmethod
    def _draft_reply(
        plugin_name: str,
        intent: str,
        sender: str,
        auto_rules: dict[str, str] | None,
        low_text: str,
    ) -> str:
        if auto_rules:
            for trigger, reply in auto_rules.items():
                if trigger.lower() in low_text:
                    return reply
        who = f" {sender}" if sender and sender != "unknown" else ""
        if intent == "spam_or_noise":
            return "[No reply — flagged as low-value/spam]"
        if intent == "positive_feedback":
            return f"Thank you so much{who}! Really glad this helped."
        if intent == "urgent_issue":
            return f"Hi{who}, I flagged this as urgent on {plugin_name} and will review it right away."
        if intent == "question":
            return f"Hi{who}, thanks for reaching out on {plugin_name}! Here's a quick draft answer for your review."
        return f"Hi{who}, thanks for the message on {plugin_name} — noted!"
