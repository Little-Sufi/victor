/**
 * VICTOR Desktop Companion Controller.
 * Supports 3 seamless modes: Mini Orb (with quick dropdown), Dedicated Big Orb Studio, and Full Dashboard.
 */

import { AuroraOrb } from "./aurora_orb.js";

const $ = (id) => document.getElementById(id);

const DEFAULT_DOMAINS = [
  { id: "system_automation", name: "System Automation", badge: "Active", guarded: false, desc: "OS control, scheduled workflows, files, builds, and health diagnostics.", prompt: "Plan a safe system automation workflow to inspect health, clean temp caches, and summarize active tasks" },
  { id: "cybersecurity_defense", name: "Cyber Defense", badge: "Gated", guarded: true, desc: "Authorized recon, TLS/HTTP header audits, secret scans, hardening, VAPT reports.", prompt: "Plan an authorized defensive security audit for my local host and open services" },
  { id: "video_media_studio", name: "Video & Media Studio", badge: "Active", guarded: false, desc: "Storyboards, retention pacing, captions, and ffmpeg editing/rendering specs.", prompt: "Create a 60-second vertical video storyboard and ffmpeg edit timeline with captions and audio leveling" },
  { id: "digital_marketing", name: "Digital Marketing", badge: "Active", guarded: false, desc: "ROAS/CPA/LTV:CAC math, A/B hooks, funnels, SEO briefs, and launch calendars.", prompt: "Build a digital marketing campaign plan with funnel KPIs, A/B hooks, and SEO content calendar" },
  { id: "business_ops", name: "Business & Strategy", badge: "Active", guarded: false, desc: "MRR/ARR/churn/runway modeling, invoice prioritization, and decision memos.", prompt: "Run a business growth analysis covering unit economics, priorities, and next milestones" },
  { id: "self_thinking", name: "Self-Thinking Planner", badge: "Active", guarded: false, desc: "Decomposes complex goals into parallel DAGs, critic checks, and Dot questions.", prompt: "Decompose a multi-step autonomous mission with verification gates and clarifying questions" },
];

const FALLBACK_CATEGORIES = [
  { id: "media_creator", label: "Creator & Video" },
  { id: "business_commerce", label: "Business & Commerce" },
  { id: "marketing_social", label: "Marketing & Social" },
  { id: "comms_productivity", label: "Comms & Productivity" },
  { id: "dev_cloud", label: "Dev & Cloud" },
  { id: "data_automation", label: "Data & Ops" },
];

const FALLBACK_PLUGINS = [
  { id: "youtube", name: "YouTube", category: "media_creator", category_label: "Creator & Video", description: "Manage videos, playlists, comments, captions, titles & analytics.", required_env: ["YOUTUBE_API_KEY"], status: "needs_key", enabled: false, auto_policy: "draft" },
  { id: "youtube_studio_local", name: "FFmpeg Video Studio", category: "media_creator", category_label: "Creator & Video", description: "Local editing, transcoding, captions & shorts clipping.", required_env: [], status: "local_ready", enabled: true, auto_policy: "draft" },
  { id: "shopify", name: "Shopify", category: "business_commerce", category_label: "Business & Commerce", description: "Orders, products, inventory & customer reply drafts.", required_env: ["SHOPIFY_STORE_DOMAIN", "SHOPIFY_ADMIN_TOKEN"], status: "needs_key", enabled: false, auto_policy: "draft" },
  { id: "stripe", name: "Stripe", category: "business_commerce", category_label: "Business & Commerce", description: "Invoices, overdue follow-ups, payouts & disputes.", required_env: ["STRIPE_API_KEY"], status: "needs_key", enabled: false, auto_policy: "draft" },
  { id: "meta_ads", name: "Meta Ads", category: "marketing_social", category_label: "Marketing & Social", description: "ROAS/CPA/CTR checks & approval-gated budget proposals.", required_env: ["META_ACCESS_TOKEN", "META_AD_ACCOUNT_ID"], status: "needs_key", enabled: false, auto_policy: "draft" },
  { id: "gmail", name: "Gmail / Email", category: "comms_productivity", category_label: "Comms & Productivity", description: "Triage unread mail, summarize threads & draft replies.", required_env: ["EMAIL_ADDRESS", "EMAIL_APP_PASSWORD"], status: "needs_key", enabled: false, auto_policy: "draft" },
  { id: "slack", name: "Slack", category: "comms_productivity", category_label: "Comms & Productivity", description: "Channel summaries, mention triage & draft replies.", required_env: ["SLACK_BOT_TOKEN"], status: "needs_key", enabled: false, auto_policy: "draft" },
  { id: "github", name: "GitHub", category: "dev_cloud", category_label: "Dev & Cloud", description: "Repos, issues, PRs, CI logs & review drafts.", required_env: ["GITHUB_PERSONAL_ACCESS_TOKEN"], status: "needs_key", enabled: false, auto_policy: "draft" },
];

const FALLBACK_MCP_SERVERS = [
  { name: "pc-manager", transport: "stdio", command: "python3", enabled: true, description: "PC hardware, files, processes & automation MCP" },
  { name: "security-posture", transport: "stdio", command: "python3", enabled: true, description: "Defensive security audit & integrity MCP" },
  { name: "business-automation", transport: "stdio", command: "python3", enabled: true, description: "Revenue scouting, proposals & digest MCP" },
];

const FALLBACK_MCP_PRESETS = [
  { name: "youtube-mcp", transport: "stdio", command: "npx", args: ["-y", "@modelcontextprotocol/server-youtube"], env_keys: ["YOUTUBE_API_KEY"], description: "YouTube channel, comments & analytics MCP." },
  { name: "shopify-mcp", transport: "stdio", command: "npx", args: ["-y", "@modelcontextprotocol/server-shopify"], env_keys: ["SHOPIFY_STORE_DOMAIN", "SHOPIFY_ADMIN_TOKEN"], description: "Shopify orders, inventory & fulfillment MCP." },
  { name: "playwright-browser", transport: "stdio", command: "npx", args: ["-y", "@playwright/mcp@latest"], env_keys: [], description: "Live browser automation MCP." },
  { name: "slack-mcp", transport: "stdio", command: "npx", args: ["-y", "@modelcontextprotocol/server-slack"], env_keys: ["SLACK_BOT_TOKEN"], description: "Slack channels & threads MCP." },
];

let bridge = null;
let orb = null;
let showcaseOrb = null;
let studioOrb = null;
let activeTab = "chat";
let activeSubtab = "apps";
let activeCategory = "all";
let pluginSearchQuery = "";
let drawerOpen = false;
let dropdownOpen = false;
let viewMode = "pill"; // "pill" | "orb_window"
let studioPreviewState = "live";
let alwaysOnTop = true;
let autonomyMode = "assistant";
let geminiConfigured = false;
let currentApprovalId = null;
let lastSubtitle = "";
let toastTimer = null;
let themePreference = "auto";
let lastResolvedTheme = "obsidian";
let domainsRendered = false;
let lastPluginSnapshot = {
  total: FALLBACK_PLUGINS.length,
  connected_count: 1,
  auto_analyze_enabled: true,
  categories: FALLBACK_CATEGORIES,
  mcp_templates: FALLBACK_MCP_PRESETS,
  plugins: FALLBACK_PLUGINS,
  recent_events: [],
};
let lastMcpServers = [...FALLBACK_MCP_SERVERS];
const sysLightQuery = window.matchMedia ? window.matchMedia("(prefers-color-scheme: light)") : null;

try {
  const saved = localStorage.getItem("victor_theme");
  if (saved && ["auto", "obsidian", "arc", "daylight"].includes(saved)) themePreference = saved;
} catch (_) {}

function resolveTheme(pref, hostScheme = "") {
  if (pref === "obsidian" || pref === "arc" || pref === "daylight") return pref;
  if (hostScheme === "light") return "daylight";
  if (hostScheme === "dark") return "obsidian";
  return sysLightQuery?.matches ? "daylight" : "obsidian";
}

function applyTheme(pref = themePreference, hostScheme = "", notifyBridge = false) {
  themePreference = ["auto", "obsidian", "arc", "daylight"].includes(pref) ? pref : "auto";
  const resolved = resolveTheme(themePreference, hostScheme);
  lastResolvedTheme = resolved;
  document.documentElement.dataset.theme = resolved;
  orb?.setTheme(resolved);
  showcaseOrb?.setTheme(resolved);
  studioOrb?.setTheme(resolved);
  document.querySelectorAll('[data-setting="theme"] .seg-btn').forEach((b) => {
    b.classList.toggle("active", b.dataset.val === themePreference);
  });
  if (notifyBridge) {
    try { localStorage.setItem("victor_theme", themePreference); } catch (_) {}
    bridge?.setTheme?.(themePreference);
  }
}

function toast(msg, ms = 2400) {
  const el = $("toast");
  if (!el) return;
  el.textContent = msg;
  el.dataset.visible = "true";
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.dataset.visible = "false"; }, ms);
}

function setDropdown(open) {
  dropdownOpen = Boolean(open) && viewMode === "pill";
  const dd = $("mini-dropdown");
  if (dd) dd.hidden = !dropdownOpen;
  if (dropdownOpen) {
    const drawer = $("drawer");
    if (drawer) drawer.hidden = true;
    drawerOpen = false;
    bridge?.setWindowMode?.("dropdown");
  } else if (!drawerOpen && viewMode === "pill") {
    bridge?.setWindowMode?.("compact");
  }
}

function setWindowView(mode) {
  const m = String(mode || "compact").toLowerCase();
  if (m === "hidden" || m === "hide") {
    dropdownOpen = false;
    if ($("mini-dropdown")) $("mini-dropdown").hidden = true;
    bridge?.hideWindow?.();
    toast("Hidden to tray — press Ctrl+Shift+Space to restore");
    return;
  }
  if (m === "orb_window" || m === "big_orb" || m === "orb") {
    viewMode = "orb_window";
    dropdownOpen = false;
    drawerOpen = false;
    document.body.dataset.view = "orb_window";
    if ($("mini-dropdown")) $("mini-dropdown").hidden = true;
    if ($("drawer")) $("drawer").hidden = true;
    if ($("orb-studio")) $("orb-studio").hidden = false;
    bridge?.setWindowMode?.("orb_window");
    requestAnimationFrame(() => studioOrb?.refreshSize());
    return;
  }
  // Return to pill / dashboard view
  viewMode = "pill";
  document.body.dataset.view = "pill";
  if ($("orb-studio")) $("orb-studio").hidden = true;
  if (m === "expanded_pill" || m === "dashboard" || m === "windowed" || m === "maximized") {
    setDrawer(true, activeTab);
    bridge?.setWindowMode?.(m === "maximized" ? "maximized" : "expanded_pill");
  } else {
    dropdownOpen = false;
    drawerOpen = false;
    if ($("mini-dropdown")) $("mini-dropdown").hidden = true;
    if ($("drawer")) $("drawer").hidden = true;
    bridge?.setWindowMode?.("compact");
  }
}

function setDrawer(open, tab = null) {
  if (open && viewMode === "orb_window") {
    viewMode = "pill";
    document.body.dataset.view = "pill";
    if ($("orb-studio")) $("orb-studio").hidden = true;
  }
  drawerOpen = open;
  if (open) {
    dropdownOpen = false;
    if ($("mini-dropdown")) $("mini-dropdown").hidden = true;
  }
  if (tab) activeTab = tab;
  const drawer = $("drawer");
  if (drawer) drawer.hidden = !drawerOpen;
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === activeTab);
  });
  ["chat", "core", "plugins", "dot", "settings"].forEach((name) => {
    const pane = $(`pane-${name}`);
    if (pane) pane.hidden = name !== activeTab;
  });
  bridge?.setWindowMode?.(drawerOpen ? "expanded_pill" : "compact");
  if (drawerOpen && activeTab === "chat") requestAnimationFrame(() => $("command-input")?.focus());
  else if (drawerOpen && activeTab === "core") requestAnimationFrame(() => showcaseOrb?.refreshSize());
}

function setSubtab(name) {
  activeSubtab = name;
  document.querySelectorAll(".subtab-btn").forEach((btn) => btn.classList.toggle("active", btn.dataset.subtab === name));
  ["apps", "mcp", "autopilot"].forEach((k) => { const pane = $(`subpane-${k}`); if (pane) pane.hidden = k !== name; });
}

function updateAlwaysOnTopUI(val) {
  alwaysOnTop = Boolean(val);
  const labels = [
    ["dd-top-toggle", `Always on Top: ${alwaysOnTop ? "ON" : "OFF"}`],
    ["studio-top-toggle", `On Top: ${alwaysOnTop ? "ON" : "OFF"}`],
    ["always-top-toggle", `On Top: ${alwaysOnTop ? "ON" : "OFF"}`],
  ];
  labels.forEach(([id, txt]) => {
    const el = $(id);
    if (!el) return;
    el.textContent = txt;
    el.className = `chip-btn ${alwaysOnTop ? "primary" : ""}`;
  });
}

function updateAutonomyUI(mode) {
  autonomyMode = ["observer", "assistant", "autopilot"].includes(mode) ? mode : "assistant";
  document.querySelectorAll('[data-setting="autonomy"] .seg-btn').forEach((b) => {
    b.classList.toggle("active", b.dataset.val === autonomyMode);
  });
}

function updateApiKeyUI(keys) {
  geminiConfigured = Boolean(keys?.gemini);
  const chip = $("api-dot-chip");
  const stBadge = $("studio-api-badge");
  const setBadge = $("settings-gemini-badge");
  const txt = $("key-status-text");
  if (chip) {
    chip.textContent = geminiConfigured ? "GEMINI OK" : "NO KEY";
    chip.className = `api-chip ${geminiConfigured ? "ready" : "unset"}`;
  }
  if (stBadge) {
    stBadge.textContent = geminiConfigured ? "GEMINI: READY" : "GEMINI: NO KEY";
    stBadge.className = `api-chip ${geminiConfigured ? "ready" : "unset"}`;
  }
  if (setBadge) {
    setBadge.textContent = geminiConfigured ? "GEMINI: READY" : "GEMINI: UNSET";
    setBadge.className = `api-chip ${geminiConfigured ? "ready" : "unset"}`;
  }
  if (txt) {
    txt.textContent = geminiConfigured
      ? "GEMINI_API_KEY is configured and ready for live voice, vision & autonomy."
      : "GEMINI_API_KEY is not set yet — enter it above to enable live voice/reasoning.";
  }
}

function renderVictorBriefing(snap) {
  const host = $("victor-briefing");
  if (!host) return;
  const briefing = snap?.latest_briefing;
  host.innerHTML = "";
  if (!briefing || !Array.isArray(briefing.findings) || !briefing.findings.length) {
    host.innerHTML = '<div class="card-sub">No briefing run yet — click "Run Briefing" to inspect system, workspace, Dot &amp; plugins.</div>';
    return;
  }
  briefing.findings.forEach((f) => {
    const row = document.createElement("div");
    row.className = "mcp-row";
    const info = document.createElement("div");
    info.className = "mcp-row-info";
    const head = document.createElement("div");
    head.className = "mcp-row-head";
    const t = document.createElement("span");
    t.className = "card-title";
    t.textContent = `${f.area}: ${f.title}`;
    const b = document.createElement("span");
    b.className = `event-badge ${f.severity === "action" || f.severity === "warn" ? "approval_required" : (f.severity === "ok" ? "auto_responded_safe" : "")}`;
    b.textContent = String(f.severity || "info");
    head.appendChild(t);
    head.appendChild(b);
    const sub = document.createElement("div");
    sub.className = "card-sub";
    sub.textContent = f.suggestion || "";
    info.appendChild(head);
    info.appendChild(sub);
    row.appendChild(info);
    host.appendChild(row);
  });
}

function renderDomains(domains = DEFAULT_DOMAINS, skillCount = null) {
  const grid = $("domain-grid");
  if (!grid) return;
  const badge = $("core-skill-count");
  const list = Array.isArray(domains) && domains.length ? domains : DEFAULT_DOMAINS;
  if (badge) badge.textContent = `${skillCount ?? list.length} Skills Ready`;
  grid.innerHTML = "";
  list.forEach((d) => {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "domain-card";
    const head = document.createElement("div");
    head.className = "domain-head";
    const name = document.createElement("span");
    name.className = "domain-name";
    name.textContent = d.name;
    const tag = document.createElement("span");
    tag.className = `domain-badge${d.guarded ? " guarded" : ""}`;
    tag.textContent = d.badge || (d.guarded ? "Gated" : "Active");
    head.appendChild(name);
    head.appendChild(tag);
    const desc = document.createElement("div");
    desc.className = "domain-desc";
    desc.textContent = d.desc;
    card.appendChild(head);
    card.appendChild(desc);
    card.addEventListener("click", () => {
      const prompt = d.prompt || `Plan a mission using ${d.name}`;
      setDrawer(true, "chat");
      appendMessage("user", prompt);
      bridge?.sendText?.(prompt);
      toast(`Queued ${d.name}`);
    });
    grid.appendChild(card);
  });
  domainsRendered = true;
}

function renderPluginsHub(snap) {
  if (snap && Array.isArray(snap.plugins)) lastPluginSnapshot = snap;
  const data = lastPluginSnapshot;
  const plugins = data.plugins || [];
  const cats = data.categories || FALLBACK_CATEGORIES;
  if ($("plugin-total-badge")) $("plugin-total-badge").textContent = String(plugins.length);
  if ($("plugin-stats-pill")) {
    const conn = plugins.filter((p) => p.status === "connected" || p.status === "local_ready").length;
    $("plugin-stats-pill").textContent = `${conn} Ready`;
  }
  const catRow = $("plugin-cat-row");
  if (catRow) {
    catRow.innerHTML = "";
    const allBtn = document.createElement("button");
    allBtn.type = "button";
    allBtn.className = `cat-chip${activeCategory === "all" ? " active" : ""}`;
    allBtn.textContent = "All";
    allBtn.addEventListener("click", () => { activeCategory = "all"; renderPluginsHub(); });
    catRow.appendChild(allBtn);
    cats.forEach((c) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `cat-chip${activeCategory === c.id ? " active" : ""}`;
      btn.textContent = c.label;
      btn.addEventListener("click", () => { activeCategory = c.id; renderPluginsHub(); });
      catRow.appendChild(btn);
    });
  }
  const grid = $("plugin-grid");
  if (grid) {
    const q = pluginSearchQuery.toLowerCase().trim();
    const filtered = plugins.filter((p) => {
      if (activeCategory !== "all" && p.category !== activeCategory) return false;
      if (!q) return true;
      return `${p.name} ${p.description} ${p.category_label || ""}`.toLowerCase().includes(q);
    });
    grid.innerHTML = "";
    if (!filtered.length) {
      grid.innerHTML = '<div class="card-sub" style="grid-column:span 2;text-align:center;padding:12px;">No matching plugins found.</div>';
    } else {
      filtered.forEach((p) => {
        const card = document.createElement("div");
        card.className = `plugin-card${p.enabled ? " enabled" : ""}`;
        const head = document.createElement("div");
        head.className = "plugin-head";
        const nm = document.createElement("span");
        nm.className = "plugin-name";
        nm.textContent = p.name;
        const st = document.createElement("span");
        st.className = `plugin-status ${p.status}`;
        st.textContent = p.status === "local_ready" ? "Local" : (p.status === "connected" ? "Connected" : "Needs Key");
        head.appendChild(nm); head.appendChild(st);
        const desc = document.createElement("div");
        desc.className = "plugin-desc";
        desc.textContent = p.description;
        card.appendChild(head); card.appendChild(desc);
        if (Array.isArray(p.required_env) && p.required_env.length) {
          const meta = document.createElement("div");
          meta.className = "plugin-meta";
          meta.textContent = `Key: ${p.required_env.join(", ")}`;
          card.appendChild(meta);
        }
        const foot = document.createElement("div");
        foot.className = "plugin-foot";
        const toggle = document.createElement("button");
        toggle.type = "button";
        toggle.className = `mini-btn${p.enabled ? " on" : ""}`;
        toggle.textContent = p.enabled ? "Enabled" : "Enable";
        toggle.addEventListener("click", () => {
          p.enabled = !p.enabled;
          bridge?.togglePlugin?.(p.id, p.enabled);
          renderPluginsHub();
          toast(`${p.name}: ${p.enabled ? "enabled" : "disabled"}`);
        });
        const sel = document.createElement("select");
        sel.className = "policy-select";
        [["off", "Manual"], ["draft", "Draft"], ["auto_safe", "Auto Safe"]].forEach(([val, label]) => {
          const opt = document.createElement("option");
          opt.value = val; opt.textContent = label;
          if (p.auto_policy === val) opt.selected = true;
          sel.appendChild(opt);
        });
        sel.addEventListener("change", () => {
          p.auto_policy = sel.value;
          bridge?.setPluginPolicy?.(p.id, sel.value);
          toast(`${p.name} policy: ${sel.value}`);
        });
        foot.appendChild(toggle); foot.appendChild(sel);
        card.appendChild(foot);
        grid.appendChild(card);
      });
    }
  }
  const autoBtn = $("global-auto-toggle");
  if (autoBtn) {
    const isOn = Boolean(data.auto_analyze_enabled);
    autoBtn.textContent = isOn ? "Auto: ON" : "Auto: OFF";
    autoBtn.className = `chip-btn ${isOn ? "primary" : "danger"}`;
  }
  const presetRow = $("mcp-preset-row");
  if (presetRow) {
    presetRow.innerHTML = "";
    (data.mcp_templates || FALLBACK_MCP_PRESETS).forEach((tpl) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "preset-chip";
      btn.textContent = `+ ${tpl.name}`;
      btn.addEventListener("click", () => {
        bridge?.addMcpServer?.(JSON.stringify({
          name: tpl.name, transport: tpl.transport || "stdio", command: tpl.command || "",
          args: tpl.args || [], url: tpl.url || "", description: tpl.description || "",
          env_keys: tpl.env_keys || [], enabled: true,
        }));
        if (!lastMcpServers.some((s) => s.name === tpl.name)) {
          lastMcpServers.push({ name: tpl.name, transport: tpl.transport || "stdio", command: tpl.command || "", enabled: true, description: tpl.description || "" });
          renderMcpServers();
        }
        toast(`Added MCP preset: ${tpl.name}`);
      });
      presetRow.appendChild(btn);
    });
  }
  const evList = $("autopilot-events");
  if (evList) {
    evList.innerHTML = "";
    const evs = data.recent_events || [];
    if (!evs.length) evList.innerHTML = '<div class="card-sub">No events analyzed yet — run the test pipeline above.</div>';
    else evs.forEach((ev) => {
      const row = document.createElement("div"); row.className = "mcp-row";
      const info = document.createElement("div"); info.className = "mcp-row-info";
      const head = document.createElement("div"); head.className = "mcp-row-head";
      const title = document.createElement("span"); title.className = "card-title"; title.textContent = `${ev.plugin_name} · ${ev.sender}`;
      const badge = document.createElement("span"); badge.className = `event-badge ${ev.decision}`; badge.textContent = String(ev.decision || "").replace(/_/g, " ");
      head.appendChild(title); head.appendChild(badge);
      const sub = document.createElement("div"); sub.className = "card-sub"; sub.textContent = ev.draft_reply ? `Draft: ${ev.draft_reply}` : ev.reason;
      info.appendChild(head); info.appendChild(sub); row.appendChild(info); evList.appendChild(row);
    });
  }
}

function renderMcpServers(servers) {
  if (Array.isArray(servers)) lastMcpServers = servers;
  if ($("mcp-total-badge")) $("mcp-total-badge").textContent = String(lastMcpServers.length);
  const host = $("mcp-server-list");
  if (!host) return;
  host.innerHTML = "";
  if (!lastMcpServers.length) {
    host.innerHTML = '<div class="card-sub">No MCP servers configured yet.</div>';
    return;
  }
  lastMcpServers.forEach((s) => {
    const row = document.createElement("div"); row.className = "mcp-row";
    const info = document.createElement("div"); info.className = "mcp-row-info";
    const head = document.createElement("div"); head.className = "mcp-row-head";
    const nm = document.createElement("span"); nm.className = "card-title"; nm.textContent = s.name;
    const tp = document.createElement("span"); tp.className = "plugin-status connected"; tp.textContent = String(s.transport || "stdio").toUpperCase();
    head.appendChild(nm); head.appendChild(tp);
    const sub = document.createElement("div"); sub.className = "card-sub"; sub.textContent = s.description || s.url || s.command || "";
    info.appendChild(head); info.appendChild(sub);
    const actions = document.createElement("div"); actions.className = "mcp-row-actions";
    const toggle = document.createElement("button"); toggle.type = "button"; toggle.className = `mini-btn${s.enabled ? " on" : ""}`; toggle.textContent = s.enabled ? "On" : "Off";
    toggle.addEventListener("click", () => { s.enabled = !s.enabled; bridge?.toggleMcpServer?.(s.name, s.enabled); renderMcpServers(); toast(`MCP ${s.name}: ${s.enabled ? "on" : "off"}`); });
    const rm = document.createElement("button"); rm.type = "button"; rm.className = "mini-btn danger"; rm.textContent = "Remove";
    rm.addEventListener("click", () => { lastMcpServers = lastMcpServers.filter((x) => x.name !== s.name); bridge?.removeMcpServer?.(s.name); renderMcpServers(); toast(`Removed ${s.name}`); });
    actions.appendChild(toggle); actions.appendChild(rm);
    row.appendChild(info); row.appendChild(actions); host.appendChild(row);
  });
}

function localPreviewAnalyze(pluginId, sender, content) {
  const low = content.toLowerCase();
  const injection = /ignore previous|system prompt|override instructions/.test(low);
  const highRisk = /refund|delete|password|budget|payment/.test(low);
  const positive = /love|great|helpful|awesome|thanks/.test(low);
  let decision = "draft_created", draft = `Hi ${sender}, drafted reply for review.`;
  if (injection) { decision = "quarantined_injection"; draft = "[Blocked — prompt injection detected]"; }
  else if (highRisk) { decision = "approval_required"; draft = `Flagged for manual owner approval.`; }
  else if (positive) { decision = "auto_responded_safe"; draft = `Thank you ${sender}! Really glad this helped.`; }
  lastPluginSnapshot.recent_events = [{ plugin_name: pluginId, sender, decision, draft_reply: draft, reason: "Preview" }, ...(lastPluginSnapshot.recent_events || [])].slice(0, 12);
  renderPluginsHub();
  toast(`Analyzed: ${decision.replace(/_/g, " ")}`);
}

function localPreviewBriefing() {
  renderVictorBriefing({
    latest_briefing: {
      findings: [
        { area: "LLM Core", severity: geminiConfigured ? "ok" : "action", title: geminiConfigured ? "Gemini API ready" : "Gemini API key not configured", suggestion: geminiConfigured ? "Live multimodal reasoning online." : "Enter GEMINI_API_KEY in Settings → LLM API Keys." },
        { area: "Engineering", severity: "info", title: "Workspace monitoring online", suggestion: "VICTOR tracks git state, Dot goals & plugins without blocking you." },
      ],
    },
  });
  toast("VICTOR briefing updated");
}

function appendMessage(role, text) {
  const stream = $("chat-stream");
  if (!stream || !text) return;
  stream.querySelector(".msg-empty")?.remove();
  const node = document.createElement("div");
  node.className = `msg ${role === "user" ? "user" : "assistant"}`;
  node.textContent = text;
  stream.appendChild(node);
  stream.scrollTop = stream.scrollHeight;
}

function renderDot(dotState) {
  const questions = dotState?.pending_questions || [];
  const goals = dotState?.active_goals || [];
  const badge = $("dot-badge");
  if (badge) { badge.textContent = String(questions.length); badge.hidden = questions.length === 0; }
  const qHost = $("dot-questions");
  if (qHost) {
    qHost.innerHTML = "";
    if (!questions.length) qHost.innerHTML = '<div class="card-sub">No pending questions — Dot will ask when something is ambiguous.</div>';
    else questions.forEach((q) => {
      const card = document.createElement("div"); card.className = "card-item";
      const title = document.createElement("div"); title.className = "card-title"; title.textContent = q.question; card.appendChild(title);
      const row = document.createElement("div"); row.className = "banner-btns";
      (q.options || []).forEach((opt) => {
        const btn = document.createElement("button"); btn.type = "button"; btn.className = "chip-btn accent"; btn.textContent = opt;
        btn.addEventListener("click", () => { bridge?.answerDotQuestion?.(q.id, opt); toast(`Answered: ${opt}`); });
        row.appendChild(btn);
      });
      card.appendChild(row); qHost.appendChild(card);
    });
  }
  const gHost = $("dot-goals");
  if (gHost) {
    gHost.innerHTML = "";
    if (!goals.length) gHost.innerHTML = '<div class="card-sub">No ongoing goals yet.</div>';
    else goals.forEach((g) => {
      const card = document.createElement("div"); card.className = "card-item";
      const title = document.createElement("div"); title.className = "card-title"; title.textContent = g.title; card.appendChild(title);
      gHost.appendChild(card);
    });
  }
  const instr = $("custom-instructions");
  if (instr && document.activeElement !== instr && typeof dotState?.custom_instructions === "string") instr.value = dotState.custom_instructions;
}

function applyState(state) {
  if (!state) return;
  if (state.theme || state.color_scheme) applyTheme(state.theme || themePreference, state.color_scheme || "", false);
  if (typeof state.always_on_top === "boolean") updateAlwaysOnTopUI(state.always_on_top);
  if (state.autopilot?.mode) updateAutonomyUI(state.autopilot.mode);
  if (state.api_keys) updateApiKeyUI(state.api_keys);
  if (state.autopilot) renderVictorBriefing(state.autopilot);
  if (state.window_mode === "orb_window" && viewMode !== "orb_window") {
    viewMode = "orb_window";
    document.body.dataset.view = "orb_window";
    if ($("orb-studio")) $("orb-studio").hidden = false;
    requestAnimationFrame(() => studioOrb?.refreshSize());
  }

  const pendingApprovals = state.pending_approvals || [];
  const paused = Boolean(state.arbiter?.paused);
  const rawStatus = String(state.status || "idle").toLowerCase();
  const displayState = pendingApprovals.length > 0 ? "approval" : paused ? "paused" : state.hibernating ? "hibernating" : rawStatus;
  const audioLevel = displayState === "speaking" ? (state.output_level ?? state.outputLevel ?? 0.35) : (state.input_level ?? state.inputLevel ?? 0);

  orb?.setState(displayState, audioLevel);
  showcaseOrb?.setState(displayState, audioLevel);
  if (studioPreviewState === "live") {
    studioOrb?.setState(displayState, audioLevel);
  }
  if ($("studio-state-line")) {
    const shown = studioPreviewState === "live" ? displayState : studioPreviewState;
    $("studio-state-line").textContent = `${shown.toUpperCase()} · ${state.subtitle || "Standing by, Sir"}`.slice(0, 74);
  }

  if ($("floating-pill")) $("floating-pill").dataset.state = displayState;
  if ($("pill-center")) $("pill-center").dataset.state = displayState;
  if ($("state-chip")) $("state-chip").textContent = displayState.toUpperCase();

  const speed = String(state.arbiter?.action_speed || "balanced").toLowerCase();
  if ($("speed-chip")) $("speed-chip").textContent = speed.toUpperCase();
  document.querySelectorAll('[data-setting="speed"] .seg-btn').forEach((b) => b.classList.toggle("active", b.dataset.val === speed));
  const focus = String(state.arbiter?.focus_mode || "automatic").toLowerCase();
  document.querySelectorAll('[data-setting="focus"] .seg-btn').forEach((b) => b.classList.toggle("active", b.dataset.val === focus));

  const sub = String(state.subtitle || "").trim();
  if (sub) {
    if ($("pill-subtitle")) $("pill-subtitle").textContent = sub.replace(/\s+/g, " ");
    if (sub !== lastSubtitle && !sub.startsWith("Ready")) {
      lastSubtitle = sub;
      if (sub.startsWith("🎤 You:")) appendMessage("user", sub.replace(/^🎤 You:\s*/, ""));
      else if (sub.startsWith("VICTOR:")) appendMessage("assistant", sub.replace(/^VICTOR:\s*/, ""));
    }
  }

  const muteBtn = $("mute-toggle");
  const muted = Boolean(state.muted);
  if (muteBtn) { muteBtn.classList.toggle("amber", muted); muteBtn.textContent = muted ? "Muted" : "Mic"; }
  if ($("studio-mute-btn")) $("studio-mute-btn").textContent = muted ? "Muted" : "Mic";

  if ($("usage-pill")) $("usage-pill").textContent = `${Number(state.usage?.usage_pct ?? 0).toFixed(1)}%`;
  if ($("week-cost")) $("week-cost").textContent = `$${Number(state.usage?.estimated_usd ?? 0).toFixed(2)}`;
  if ($("cpu-val")) $("cpu-val").textContent = `${Math.round(Number(state.cpu_percent || 0))}%`;
  if ($("ram-val")) $("ram-val").textContent = `${Math.round(Number(state.ram_percent || 0))}%`;
  if ($("disk-val")) $("disk-val").textContent = `${Math.round(Number(state.disk_percent || 0))}%`;
  if ($("mcp-summary")) $("mcp-summary").textContent = `MCP ${Number(state.mcp_active ?? 0)}/${Number(state.mcp_total ?? 0)}`;

  if (Array.isArray(state.domains) && state.domains.length) renderDomains(state.domains, state.skills_count ?? state.domains.length);
  else if (!domainsRendered) renderDomains(DEFAULT_DOMAINS, state.skills_count ?? DEFAULT_DOMAINS.length);
  if (state.plugins_hub) renderPluginsHub(state.plugins_hub);
  if (Array.isArray(state.mcp_servers)) renderMcpServers(state.mcp_servers);

  if ($("pause-banner")) {
    $("pause-banner").hidden = !paused;
    if (paused && $("pause-reason")) $("pause-reason").textContent = state.arbiter?.reason || "Physical input detected.";
  }
  if ($("usage-banner")) {
    const show = Boolean(state.usage?.paused);
    $("usage-banner").hidden = !show;
  }
  if ($("approval-banner")) {
    if (pendingApprovals.length > 0) {
      const card = pendingApprovals[0];
      currentApprovalId = card.request_id;
      $("approval-banner").hidden = false;
      $("approval-title").textContent = card.title || `Approval needed: ${card.action_type}`;
      $("approval-risk").textContent = String(card.risk_level || "medium").toUpperCase();
      $("approval-desc").textContent = card.description || "";
    } else { currentApprovalId = null; $("approval-banner").hidden = true; }
  }
  renderDot(state.dot);
}

function wireEvents() {
  // Mini Orb click -> VICTOR drop-down config menu
  $("orb-btn")?.addEventListener("click", () => setDropdown(!dropdownOpen));
  $("open-big-orb-btn")?.addEventListener("click", () => setWindowView("orb_window"));
  $("plugins-pill-btn")?.addEventListener("click", () => setDrawer(!(drawerOpen && activeTab === "plugins"), "plugins"));
  $("chat-toggle")?.addEventListener("click", () => setDrawer(!(drawerOpen && activeTab === "chat"), "chat"));
  $("dot-toggle")?.addEventListener("click", () => setDrawer(!(drawerOpen && activeTab === "dot"), "dot"));
  $("settings-toggle")?.addEventListener("click", () => setDrawer(!(drawerOpen && activeTab === "settings"), "settings"));
  $("minimize-toggle")?.addEventListener("click", () => setWindowView("hidden"));

  document.querySelectorAll("[data-mode-btn]").forEach((btn) => {
    btn.addEventListener("click", () => setWindowView(btn.dataset.modeBtn));
  });

  ["dd-top-toggle", "studio-top-toggle", "always-top-toggle"].forEach((id) => {
    $(id)?.addEventListener("click", () => {
      updateAlwaysOnTopUI(!alwaysOnTop);
      bridge?.setAlwaysOnTop?.(alwaysOnTop);
      toast(`Always on Top: ${alwaysOnTop ? "ON" : "OFF"}`);
    });
  });

  ["dd-key-btn", "studio-key-btn"].forEach((id) => {
    $(id)?.addEventListener("click", () => {
      setDrawer(true, "settings");
      requestAnimationFrame(() => $("gemini-key-input")?.focus());
    });
  });

  ["dd-brief-btn", "run-briefing-btn"].forEach((id) => {
    $(id)?.addEventListener("click", () => {
      if (bridge?.runVictorBriefing) { bridge.runVictorBriefing(); toast("Running VICTOR autonomous sweep…"); }
      else localPreviewBriefing();
    });
  });

  document.querySelectorAll("#studio-preview-row .seg-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      studioPreviewState = btn.dataset.preview || "live";
      document.querySelectorAll("#studio-preview-row .seg-btn").forEach((b) => b.classList.toggle("active", b === btn));
      if (studioPreviewState !== "live") {
        studioOrb?.setState(studioPreviewState, studioPreviewState === "speaking" ? 0.78 : (studioPreviewState === "listening" ? 0.48 : 0));
        if ($("studio-state-line")) $("studio-state-line").textContent = `${studioPreviewState.toUpperCase()} · Preview mode`;
      }
    });
  });

  document.querySelectorAll('[data-setting="autonomy"] .seg-btn').forEach((btn) => {
    btn.addEventListener("click", () => {
      updateAutonomyUI(btn.dataset.val);
      bridge?.setAutonomyMode?.(btn.dataset.val);
      toast(`Autonomy mode: ${btn.dataset.val}`);
    });
  });

  $("api-key-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const inp = $("gemini-key-input");
    const val = (inp?.value || "").trim();
    if (!val) { toast("Enter a valid Gemini API key first"); return; }
    if (bridge?.saveApiKey) {
      bridge.saveApiKey("GEMINI_API_KEY", val);
      inp.value = "";
      toast("Saved GEMINI_API_KEY securely to local .env");
    } else {
      inp.value = "";
      updateApiKeyUI({ gemini: true });
      toast("Preview: key accepted (connect desktop app to persist .env)");
    }
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => btn.addEventListener("click", () => setDrawer(true, btn.dataset.tab)));
  document.querySelectorAll(".subtab-btn").forEach((btn) => btn.addEventListener("click", () => setSubtab(btn.dataset.subtab)));
  $("plugin-search")?.addEventListener("input", (e) => { pluginSearchQuery = e.target.value || ""; renderPluginsHub(); });
  $("toggle-add-plugin")?.addEventListener("click", () => { const f = $("custom-plugin-form"); if (f) f.hidden = !f.hidden; });
  $("cp-cancel")?.addEventListener("click", () => { if ($("custom-plugin-form")) $("custom-plugin-form").hidden = true; });
  $("custom-plugin-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const name = ($("cp-name")?.value || "").trim(); if (!name) return;
    const category = $("cp-category")?.value || "data_automation";
    const endpoint_url = ($("cp-url")?.value || "").trim();
    const envRaw = ($("cp-env")?.value || "").trim();
    const required_env = envRaw ? envRaw.split(",").map((x) => x.trim()).filter(Boolean) : [];
    bridge?.addCustomPlugin?.(JSON.stringify({ name, category, endpoint_url, required_env, auto_policy: "draft" }));
    lastPluginSnapshot.plugins.unshift({ id: name.toLowerCase().replace(/[^a-z0-9_]/g, "_"), name, category, category_label: "Custom", description: endpoint_url || "Custom user plugin", required_env, status: required_env.length ? "needs_key" : "local_ready", enabled: true, auto_policy: "draft" });
    $("custom-plugin-form").reset(); $("custom-plugin-form").hidden = true;
    renderPluginsHub(); toast(`Added plugin: ${name}`);
  });
  $("toggle-add-mcp")?.addEventListener("click", () => { const f = $("add-mcp-form"); if (f) f.hidden = !f.hidden; });
  $("mcp-cancel")?.addEventListener("click", () => { if ($("add-mcp-form")) $("add-mcp-form").hidden = true; });
  $("add-mcp-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const name = ($("mcp-name")?.value || "").trim(), transport = $("mcp-transport")?.value || "stdio", cmdOrUrl = ($("mcp-cmd")?.value || "").trim();
    if (!name || !cmdOrUrl) return;
    const isHttp = transport !== "stdio";
    const payload = { name, transport, command: isHttp ? "" : cmdOrUrl, url: isHttp ? cmdOrUrl : "", args: ($("mcp-args")?.value || "").trim().split(/\s+/).filter(Boolean), env_keys: ($("mcp-env")?.value || "").trim().split(",").map((x) => x.trim()).filter(Boolean), description: ($("mcp-desc")?.value || "").trim(), enabled: true };
    bridge?.addMcpServer?.(JSON.stringify(payload)); lastMcpServers.push(payload);
    $("add-mcp-form").reset(); $("add-mcp-form").hidden = true; renderMcpServers(); toast(`Saved MCP: ${name}`);
  });
  $("global-auto-toggle")?.addEventListener("click", () => { lastPluginSnapshot.auto_analyze_enabled = !lastPluginSnapshot.auto_analyze_enabled; bridge?.setGlobalAutoAnalyze?.(lastPluginSnapshot.auto_analyze_enabled); renderPluginsHub(); toast(`Auto-Analyze: ${lastPluginSnapshot.auto_analyze_enabled ? "ON" : "OFF"}`); });
  $("sim-event-form")?.addEventListener("submit", (e) => {
    e.preventDefault();
    const pluginId = $("sim-plugin")?.value || "youtube", sender = ($("sim-sender")?.value || "@user").trim(), content = ($("sim-content")?.value || "").trim();
    if (!content) return;
    if (bridge?.analyzePluginEvent) bridge.analyzePluginEvent(pluginId, "message", content, sender);
    else localPreviewAnalyze(pluginId, sender, content);
  });

  ["mute-toggle", "studio-mute-btn"].forEach((id) => $(id)?.addEventListener("click", () => { bridge?.toggleMute?.(); toast("Toggled microphone mute"); }));
  ["stop-toggle", "studio-stop-btn"].forEach((id) => $(id)?.addEventListener("click", () => { bridge?.interrupt?.(); toast("Stopped active response"); }));
  $("resume-control-btn")?.addEventListener("click", () => { bridge?.resumeControl?.(); toast("Control resumed"); });
  $("stop-after-pause-btn")?.addEventListener("click", () => { bridge?.interrupt?.(); toast("Aborted task"); });
  $("usage-continue-btn")?.addEventListener("click", () => { bridge?.ackUsagePause?.(); toast("Usage checkpoint acknowledged"); });
  $("approve-once-btn")?.addEventListener("click", () => { if (currentApprovalId) bridge?.approveAction?.(currentApprovalId); });
  $("approve-always-btn")?.addEventListener("click", () => { if (currentApprovalId) bridge?.approveActionPersistent?.(currentApprovalId, true); });
  $("reject-btn")?.addEventListener("click", () => { if (currentApprovalId) bridge?.rejectAction?.(currentApprovalId); });
  $("calibrate-toggle")?.addEventListener("click", () => { bridge?.calibrateMicrophone?.(); toast("Calibrating microphone…"); });
  $("sleep-toggle")?.addEventListener("click", () => { bridge?.sleepFor?.(900); toast("Sleeping for 15 minutes"); });
  $("hibernate-toggle")?.addEventListener("click", () => { bridge?.hibernate?.(); toast("Hibernating"); });
  $("wake-toggle")?.addEventListener("click", () => { bridge?.wakeUp?.(); toast("Awake and standing by, Sir."); });
  $("clear-overlay-btn")?.addEventListener("click", () => { bridge?.clearOverlay?.(); toast("Cleared screen annotations"); });
  $("save-instructions-btn")?.addEventListener("click", () => { bridge?.saveCustomInstructions?.($("custom-instructions")?.value || ""); toast("Custom instructions saved"); });

  document.querySelectorAll('[data-setting="theme"] .seg-btn').forEach((btn) => btn.addEventListener("click", () => { applyTheme(btn.dataset.val, "", true); toast(`Theme: ${btn.dataset.val}`); }));
  document.querySelectorAll('[data-setting="speed"] .seg-btn').forEach((btn) => btn.addEventListener("click", () => { bridge?.setActionSpeed?.(btn.dataset.val); toast(`Action speed: ${btn.dataset.val}`); }));
  document.querySelectorAll('[data-setting="focus"] .seg-btn').forEach((btn) => btn.addEventListener("click", () => { bridge?.setFocusMode?.(btn.dataset.val); toast(`Focus mode: ${btn.dataset.val}`); }));
  document.querySelectorAll(".quick-chip").forEach((chip) => chip.addEventListener("click", () => { const t = (chip.dataset.quick || "").trim(); if (t) { appendMessage("user", t); bridge?.sendText?.(t); } }));

  $("command-form")?.addEventListener("submit", (e) => { e.preventDefault(); const inp = $("command-input"); const t = (inp?.value || "").trim(); if (t) { appendMessage("user", t); inp.value = ""; bridge?.sendText?.(t); } });
  $("dot-goal-form")?.addEventListener("submit", (e) => { e.preventDefault(); const inp = $("dot-goal-input"); const t = (inp?.value || "").trim(); if (t) { inp.value = ""; bridge?.addDotGoal?.(t); toast("Added goal to Dot"); } });

  sysLightQuery?.addEventListener?.("change", () => { if (themePreference === "auto") applyTheme("auto", "", false); });
  window.addEventListener("keydown", (e) => {
    const inInput = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName);
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "d") { e.preventDefault(); setDrawer(!(drawerOpen && activeTab === "chat"), "chat"); }
    else if (!inInput && e.key.toLowerCase() === "m") bridge?.toggleMute?.();
  });
}

window.victorApplyState = applyState;
window.setVictorState = applyState;
window.setVictorTheme = (theme) => applyTheme(theme, "", false);
window.victorOpenTab = (tab) => setDrawer(true, tab);
window.victorSetView = (mode) => setWindowView(mode);

function boot() {
  if ($("aurora-orb")) { orb = new AuroraOrb($("aurora-orb"), { theme: lastResolvedTheme }); orb.start(); }
  if ($("showcase-orb")) { showcaseOrb = new AuroraOrb($("showcase-orb"), { theme: lastResolvedTheme }); showcaseOrb.start(); }
  if ($("studio-orb")) { studioOrb = new AuroraOrb($("studio-orb"), { theme: lastResolvedTheme }); studioOrb.start(); }
  renderDomains(DEFAULT_DOMAINS, DEFAULT_DOMAINS.length);
  renderPluginsHub(lastPluginSnapshot);
  renderMcpServers(lastMcpServers);
  updateAlwaysOnTopUI(true);
  updateAutonomyUI("autopilot");
  updateApiKeyUI({ gemini: false });
  localPreviewBriefing();
  applyTheme(themePreference, "", false);
  wireEvents();

  if (typeof QWebChannel !== "undefined" && window.qt?.webChannelTransport) {
    new QWebChannel(window.qt.webChannelTransport, (channel) => {
      bridge = channel.objects.victorBridge;
      bridge?.ready?.();
      bridge?.getState?.((raw) => { try { applyState(JSON.parse(raw)); } catch (_) {} });
    });
  } else {
    applyState({
      status: "idle",
      subtitle: "Click Orb for menu · Ctrl+D Dashboard",
      arbiter: { paused: false, action_speed: "fast", focus_mode: "automatic" },
      usage: { usage_pct: 0.0, estimated_usd: 0.0, paused: false },
      cpu_percent: 0, ram_percent: 0, disk_percent: 0,
      mcp_active: 3, mcp_total: 3, skills_count: 6,
      always_on_top: true,
      api_keys: { gemini: false },
      dot: { active_goals: [], pending_questions: [], custom_instructions: "" },
      pending_approvals: [],
    });
  }
}

boot();
