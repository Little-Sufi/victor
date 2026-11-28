import "./orb.js";
import { VictorGestureController } from "./gestures.js";

const $ = (id) => document.getElementById(id);
const state = {
  provider: "connecting",
  status: "idle",
  subtitle: "",
  muted: false,
  link: "BOOTING",
  window_mode: "compact",
  audio_level: 0,
  input_level: 0,
  output_level: 0,
  input_threshold: null,
  input_threshold_unit: null,
  input_threshold_level: null,
  recognition_state: "off",
  voice: "",
  spoken_language: "",
};
let bridge = null;
let tracker = null;
let cameraState = "off";
let gestureGeneration = 0;
let feedbackTimer = 0;
let activityKey = "";
const activityItems = [];
const levelHistory = { input: [], output: [] };

function setText(element, value) {
  const text = String(value ?? "");
  if (element && element.textContent !== text) element.textContent = text;
}

function showAction(message, tone = "info") {
  const feedback = $("action-feedback");
  if (!feedback) return;
  window.clearTimeout(feedbackTimer);
  setText(feedback, message);
  feedback.dataset.tone = tone;
  feedback.dataset.visible = "true";
  feedbackTimer = window.setTimeout(() => { feedback.dataset.visible = "false"; }, 2600);
}

function clampLevel(value) {
  const number = Number(value);
  return Number.isFinite(number) ? Math.max(0, Math.min(1, number)) : 0;
}

function displayStatus(next) {
  const status = String(next.status || "").toLowerCase();
  const link = String(next.link || "").toLowerCase();
  if (status === "offline" || ["offline", "disconnected", "error"].includes(link)) return "offline";
  if (["booting", "connecting", "reconnecting"].includes(link)) return "connecting";
  if (status === "speaking") return "speaking";
  if (status === "listening") return "listening";
  if (status === "thinking" || status === "processing") return "thinking";
  if (link === "local" || next.provider === "preview") return "preview";
  return "live";
}

function renderActivity() {
  const list = $("activity-timeline");
  if (!list) return;
  list.replaceChildren(...activityItems.map((item) => {
    const entry = document.createElement("li");
    entry.textContent = item;
    return entry;
  }));
}

function recordActivity(status, subtitle) {
  const detail = String(subtitle || "").trim().replace(/\s+/g, " ");
  const key = `${status}|${detail}`;
  if (key === activityKey) return;
  activityKey = key;
  activityItems.unshift(`${status.toUpperCase()}${detail ? ` · ${detail}` : ""}`);
  activityItems.splice(6);
  renderActivity();
}

function updateLevel(kind, value) {
  const level = clampLevel(value);
  const percent = `${Math.round(level * 100)}%`;
  const bar = $(`${kind}-level-bar`);
  const valueLabel = $(`${kind}-level-value`);
  if (bar) bar.firstElementChild.style.width = percent;
  setText(valueLabel, percent);
  levelHistory[kind].push(level);
  if (levelHistory[kind].length > 12) levelHistory[kind].splice(0, levelHistory[kind].length - 12);
  const sparkline = $(`${kind}-sparkline`);
  if (!sparkline) return;
  while (sparkline.children.length < 12) sparkline.appendChild(document.createElement("i"));
  [...sparkline.children].forEach((bar, index) => {
    const point = levelHistory[kind][index] ?? 0;
    bar.style.height = `${Math.max(2, Math.round(point * 100))}%`;
  });
}

function applyState(next = {}) {
  Object.assign(state, next);
  const isMobileHud = Boolean(window.VictorAndroid) || /Android|Mobile/i.test(navigator.userAgent);
  document.body.classList.toggle("mobile-hud", isMobileHud);
  const isLargeViewport = window.innerWidth >= 800 && window.innerHeight >= 550;
  const expanded = ["expanded", "maximized", "windowed"].includes(state.window_mode) && (isLargeViewport || isMobileHud);
  document.body.classList.toggle("compact", !expanded);
  document.body.classList.toggle("expanded", expanded);
  document.body.dataset.windowMode = state.window_mode;
  $("local-toggle")?.setAttribute("aria-expanded", String(expanded));
  setText($("fullscreen-toggle"), state.window_mode === "maximized" ? "WINDOWED" : "FULLSCREEN");
  $("fullscreen-toggle")?.setAttribute("aria-pressed", String(state.window_mode === "maximized"));
  document.body.dataset.status = state.status;
  const link = String(state.link || "BOOTING").toUpperCase();
  const status = displayStatus(state);
  setText($("presentation-label"), `VICTOR / ${status.toUpperCase()}`);
  setText($("presentation-detail"), state.subtitle || "Ready when you are.");
  setText($("subtitle"), state.subtitle || "");
  setText($("link-status"), `${String(state.provider || "preview").toUpperCase()} · ${link}`);
  setText($("rail-provider"), String(state.provider || "preview").toUpperCase());
  setText($("voice-status"), state.muted ? "MIC MUTED" : `${String(state.active_character || "optimus_prime").replaceAll("_", " ").toUpperCase()} / ${String(state.voice || "").toUpperCase()}`.replace(/ \/ $/, ""));
  const languageEl = $("#language-selector");
  if (languageEl) languageEl.value = state.spoken_language || "";

  const recognitionState = String(state.recognition_state || (state.status === "listening" ? "listening" : "off"));
  setText($("voice-state"), state.muted ? "VOICE MUTED" : `VOICE ${recognitionState.replaceAll("_", " ").toUpperCase()}`);
  setText($("telemetry-link"), link);
  setText($("telemetry-recognition"), recognitionState.replaceAll("_", " ").toUpperCase());
  const threshold = Number(state.input_threshold);
  const thresholdUnit = state.input_threshold_unit || (threshold > 1 ? "pcm_rms" : "normalized_rms");
  const thresholdAvailable = Number.isFinite(threshold) && threshold > 0;
  setText($("input-threshold"), thresholdAvailable
    ? thresholdUnit === "pcm_rms" ? `${Math.round(threshold)} PCM RMS` : `${threshold.toFixed(4)} RMS`
    : "—");
  setText($("orb-state-label"), status === "live" ? "STANDBY" : status.toUpperCase());
  const badge = $("status-badge");
  if (badge) { badge.dataset.status = status; setText(badge, status === "live" ? "STANDBY" : status.toUpperCase()); }
  const voiceMeter = $("voice-meter")?.firstElementChild;
  if (voiceMeter) voiceMeter.style.width = `${Math.round(clampLevel(state.input_level ?? state.audio_level) * 100)}%`;
  updateLevel("input", state.input_level ?? state.audio_level);
  updateLevel("output", state.output_level);
  const inputBar = $("input-level-bar");
  if (inputBar) {
    if (thresholdAvailable && state.input_threshold_level != null) inputBar.style.setProperty("--threshold", `${Math.round(clampLevel(state.input_threshold_level) * 100)}%`);
    else inputBar.style.removeProperty("--threshold");
  }
  recordActivity(status, state.subtitle);
  if (state.subtitle) appendVictorChatEntry({ role: "assistant", text: state.subtitle, provider: state.provider });
  setPowerBanner(next);
  $("presentation-status").dataset.online = String(link === "ONLINE");

  // Host Hardware Telemetry & Resource Load
  if (state.cpu_percent != null) {
    const cpuPct = Math.min(100, Math.max(0, Number(state.cpu_percent) || 0));
    setText($("cpu-level-value"), `${Math.round(cpuPct)}%`);
    const cpuBar = $("cpu-level-bar")?.firstElementChild;
    if (cpuBar) cpuBar.style.width = `${Math.round(cpuPct)}%`;
  }
  if (state.load_avg) {
    setText($("cpu-load-value"), String(state.load_avg));
    setText($("top-sys-load"), String(state.load_avg));
  }
  if (state.ram_percent != null) {
    const ramPct = Math.min(100, Math.max(0, Number(state.ram_percent) || 0));
    setText($("ram-level-value"), `${Math.round(ramPct)}%`);
    const ramBar = $("ram-level-bar")?.firstElementChild;
    if (ramBar) ramBar.style.width = `${Math.round(ramPct)}%`;
  }
  if (state.ram_used && state.ram_total) {
    setText($("ram-fraction-value"), `${state.ram_used} / ${state.ram_total}`);
  }
  if (state.disk_percent != null) {
    const diskPct = Math.min(100, Math.max(0, Number(state.disk_percent) || 0));
    setText($("disk-level-value"), `${Math.round(diskPct)}%`);
    const diskBar = $("disk-level-bar")?.firstElementChild;
    if (diskBar) diskBar.style.width = `${Math.round(diskPct)}%`;
  }
  if (state.disk_free) {
    setText($("disk-free-value"), String(state.disk_free));
  }
  if (state.uptime) {
    setText($("sys-uptime-value"), String(state.uptime));
  }
  if (state.battery) {
    setText($("sys-battery-value"), String(state.battery));
  }
  if (state.mcp_tools) {
    setText($("mcp-tools-label"), `${state.mcp_tools}+ SYSTEM TOOLS`);
  }

  const mappedStatus = state.status === "thinking" ? "processing" : state.status;
  if (window.victorOrb) {
    window.victorOrb.setPresentation(expanded);
    const activeLevel = mappedStatus === "speaking"
      ? (state.output_level ?? state.audio_level ?? 0)
      : mappedStatus === "listening"
        ? (state.input_level ?? state.audio_level ?? 0)
        : (state.audio_level ?? 0);
    window.victorOrb.setAudioLevel(activeLevel);
    window.victorOrb.setStatus(
      ["speaking", "listening", "processing", "offline"].includes(mappedStatus) ? mappedStatus : "idle",
    );
    window.victorOrb.setDynamics(
      mappedStatus === "speaking" ? 1.4 : mappedStatus === "processing" ? 1.2 : 1,
      mappedStatus === "idle" ? 1.5 : 3,
      mappedStatus === "speaking" || mappedStatus === "listening",
    );
    const diagnostics = window.victorOrb.getDiagnostics?.();
    if (diagnostics) {
      setText($("orb-diagnostics"), `${diagnostics.contextLost ? "RENDERER RECOVERING" : "CORE ONLINE"} · ${diagnostics.satellites} NODES · ${diagnostics.draws} DRAWS`);
    }
  }
}
window.__victorApplyAndroidState = applyState;

window.setVictorState = applyState;

function callBridge(name, ...args) {
  if (!bridge || typeof bridge[name] !== "function") {
    return false;
  }
  bridge[name](...args);
  return true;
}

function setPowerBanner(state) {
  const banner = document.getElementById("power-banner");
  if (!banner) return;
  const hibernating = Boolean(state.hibernating);
  if (!hibernating) {
    banner.hidden = true;
    banner.classList.remove("offline");
    return;
  }
  banner.hidden = false;
  let seconds = null;
  const autoWake = /auto-wake in (\d+)s/i.exec(state.subtitle || "");
  if (autoWake) seconds = Number(autoWake[1]);
  const manual = /Hibernating for (\d+)s/i.exec(state.subtitle || "");
  if (seconds === null && manual) seconds = Number(manual[1]);
  const minutes = Math.floor(seconds / 60);
  const remaining = seconds % 60;
  const fmt = `${minutes}:${String(remaining).padStart(2, "0")}`;
  banner.textContent = `🌙 Hibernating — auto-wake in ${fmt}`;
  banner.classList.toggle("offline", state.status === "offline" || state.status === "disconnected");
}

function setCameraState(next) {
  cameraState = next;
  document.body.dataset.cameraState = next;
  setText($("gesture-state"), `GESTURES ${String(next).toUpperCase()}`);
  const toggle = $("gesture-toggle");
  if (toggle) {
    toggle.disabled = next === "starting";
    toggle.setAttribute("aria-pressed", String(next === "on"));
    setText(toggle, next === "starting" ? "INITIALIZING…" : next === "on" ? "GESTURES ON" : "GESTURES OFF");
  }
  setText($("camera-status"), next === "starting" ? "INITIALIZING" : next === "on" ? "SHOW HANDS" : "CAMERA OFF");
}

async function startGestures() {
  if (tracker || cameraState === "starting") return;
  const generation = ++gestureGeneration;
  setCameraState("starting");
  setText($("error"), "");
  showAction("SYSTEM CAMERA REQUESTED · AUDIO DISABLED");
  const nextTracker = new VictorGestureController({
    videoElement: $("camera-video"),
    canvasElement: $("camera-overlay"),
    onRotate: (theta, phi) => window.victorOrb?.rotateBy(theta, phi),
    onZoom: (factor) => window.victorOrb?.zoomBy(factor),
    onState: setCameraState,
    onStatus: (status) => {
      setText($("gesture-state"), `GESTURES ${status.mode.toUpperCase()}`);
      setText($("camera-status"), status.hands > 0
        ? `${status.hands} HAND${status.hands > 1 ? "S" : ""} · ${status.mode.toUpperCase()}`
        : "SHOW HANDS");
    },
  });
  tracker = nextTracker;
  try {
    await nextTracker.start();
    if (generation !== gestureGeneration || tracker !== nextTracker) {
      nextTracker.stop();
      return;
    }
  } catch (error) {
    tracker = null;
    nextTracker.stop();
    setCameraState("error");
    setText($("error"), error?.name === "NotAllowedError" ? "CAMERA ACCESS DENIED" : "TRACKING INIT FAILED");
    showAction(error?.name === "NotAllowedError" ? "SYSTEM CAMERA ACCESS DENIED" : "GESTURE SENSOR INIT FAILED", "error");
  }
}

function toggleGestures() {
  if (tracker) {
    gestureGeneration++;
    tracker.stop();
    tracker = null;
    setCameraState("off");
    showAction("SYSTEM CAMERA STOPPED");
  } else {
    void startGestures();
  }
}

try {
  window.initOrb?.("orb-container");
  applyState(state);
} catch (error) {
  $("webgl-error").style.display = "block";
  setText($("error"), `ORB INIT FAILED: ${error?.message || "WebGL unavailable"}`);
}

function isEditingTarget(target) {
  return target instanceof HTMLElement && (
    target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT", "BUTTON"].includes(target.tagName)
  );
}

function setWindowMode(mode) {
  if (callBridge("setWindowMode", mode)) return;
  // A file:// / static browser preview has no Qt bridge. Keep the controls
  // useful without pretending a native window changed size.
  applyState({ window_mode: mode, provider: "preview", link: "LOCAL" });
  showAction(mode === "compact" ? "COMPACT ORB MODE" : "COMMAND CENTER OPEN");
}

function toggleWindowMode() {
  setWindowMode(["expanded", "maximized", "windowed"].includes(state.window_mode) ? "compact" : "maximized");
}

function toggleFullscreen() {
  setWindowMode(state.window_mode === "maximized" ? "windowed" : "maximized");
}

function toggleMute() {
  if (callBridge("toggleMute")) return;
  applyState({ muted: !state.muted });
  showAction(state.muted ? "PREVIEW MIC INDICATOR MUTED" : "PREVIEW MIC INDICATOR UNMUTED");
}

setCameraState("off");

function closeContextMenu() {
  const menu = $("victor-context-menu");
  if (!menu) return;
  if (menu.contains(document.activeElement) && typeof document.activeElement.blur === "function") {
    document.activeElement.blur();
  }
  menu.dataset.open = "false";
  menu.setAttribute("inert", "");
  menu.setAttribute("aria-hidden", "true");
}

function openContextMenu(event) {
  event.preventDefault();
  const menu = $("victor-context-menu");
  if (!menu) return;
  const width = menu.offsetWidth || 230;
  const height = menu.offsetHeight || 150;
  menu.style.left = `${Math.max(8, Math.min(event.clientX, window.innerWidth - width - 8))}px`;
  menu.style.top = `${Math.max(8, Math.min(event.clientY, window.innerHeight - height - 8))}px`;
  menu.dataset.open = "true";
  menu.removeAttribute("inert");
  menu.setAttribute("aria-hidden", "false");
}

$("local-toggle")?.addEventListener("click", (event) => {
  event.stopPropagation();
  toggleWindowMode();
});
$("expand-toggle")?.addEventListener("click", toggleWindowMode);
$("zoom-in")?.addEventListener("click", () => { window.victorOrb?.zoomIn(); showAction("ORB ZOOM IN"); });
$("zoom-out")?.addEventListener("click", () => { window.victorOrb?.zoomOut(); showAction("ORB ZOOM OUT"); });
$("zoom-reset")?.addEventListener("click", () => { window.victorOrb?.resetView(); showAction("ORB VIEW RESET"); });
$("gesture-toggle")?.addEventListener("click", toggleGestures);
$("#language-selector")?.addEventListener("change", () => {
  if (callBridge("setSpokenLanguage", $("#language-selector").value)) {
    showAction("Spoken language switched to " + $("#language-selector").value.toUpperCase() + ".");
  }
});
$("#calibrate-toggle")?.addEventListener("click", () => {
  if (callBridge("calibrateMicrophone")) {
    setText($("voice-state"), "VOICE CALIBRATING");
  } else {
    setText($("error"), "MIC CALIBRATION · DESKTOP LINK REQUIRED");
  }
});
$("stop-toggle")?.addEventListener("click", () => {
  if (callBridge("interrupt")) return;
  applyState({ status: "idle", subtitle: "Ready when you are." });
  showAction("VOICE OUTPUT STOPPED");
});
$("#sleep-toggle")?.addEventListener("click", () => {
  if (callBridge("sleepFor", 900)) showAction("Gonna catch some ZZZs, Sir — auto-wake in 15m.");
});
$("#hibernate-toggle")?.addEventListener("click", () => {
  if (callBridge("hibernate")) showAction("Hibernating until the wake phrase. Standing by, Sir.");
});
$("#wake-toggle")?.addEventListener("click", () => {
  if (callBridge("wakeUp")) showAction("Night Night — I'll wake you when the time comes, Sir.");


});
$("fullscreen-toggle")?.addEventListener("click", toggleFullscreen);
$("minimize-toggle")?.addEventListener("click", () => setWindowMode("hidden"));
$("command-form")?.addEventListener("submit", (event) => {
  event.preventDefault();
  const input = $("command-input");
  const text = input?.value?.trim();
  if (!text) return;
  if (!bridge || typeof bridge.sendText !== "function") {
    showAction("LOCAL PREVIEW · COMMANDS NEED DESKTOP LINK", "error");
    return;
  }
  const send = $("command-send");
  if (send?.disabled) return;
  if (send) send.disabled = true;
  // sendText is a void Qt slot: clearing here means the command was handed to
  // the desktop bridge, not that the agent has finished executing it.
  try {
    appendVictorChatEntry({ role: "user", text });
    bridge.sendText(text);
    if (input.value.trim() === text) input.value = "";
    showAction("COMMAND QUEUED");
  } catch (error) {
    showAction("COMMAND NOT QUEUED · CHECK LINK OR QUEUE", "error");
    setText($("error"), error?.message || "COMMAND CHANNEL ERROR");
  } finally {
    if (send) send.disabled = false;
  }
});
$("orb-container")?.addEventListener("contextmenu", openContextMenu);
$("victor-context-menu")?.addEventListener("click", (event) => {
  const action = event.target instanceof HTMLElement ? event.target.dataset.contextAction : "";
  if (action === "reset") { window.victorOrb?.resetView(); showAction("ORB VIEW RESET"); }
  if (action === "gestures") toggleGestures();
  if (action === "mode") toggleWindowMode();
  if (action === "minimize") setWindowMode("hidden");
  closeContextMenu();
});
window.addEventListener("pointerdown", (event) => {
  const menu = $("victor-context-menu");
  if (menu?.dataset.open === "true" && event.target instanceof Node && !menu.contains(event.target)) closeContextMenu();
});

window.addEventListener("keydown", (event) => {
  if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing) return;
  if (event.key === "F11") {
    event.preventDefault();
    toggleFullscreen();
    return;
  }
  if (isEditingTarget(event.target)) return;
  if (event.key === "Escape") {
    closeContextMenu();
    setWindowMode("compact");
    return;
  }
  if (event.key === "g" || event.key === "G") { toggleGestures(); return; }
  if (event.key === "m" || event.key === "M") { toggleMute(); return; }
  if (event.key === "r" || event.key === "R") { window.victorOrb?.resetView(); showAction("ORB VIEW RESET"); return; }
  if (event.key === "+" || event.key === "=") { window.victorOrb?.zoomIn(); showAction("ORB ZOOM IN"); return; }
  if (event.key === "-" || event.key === "_") { window.victorOrb?.zoomOut(); showAction("ORB ZOOM OUT"); }
});

window.addEventListener("beforeunload", () => { tracker?.stop(); window.victorOrb?.dispose(); });

const chatEntries = [];
let lastChatKey = "";

function vcEscapeHtml(s) {
  return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
}

function vcInlineHtml(line) {
  const tokens = [];
  let s = String(line || "").replace(/`([^`]+)`/g, (_, c) => {
    const i = tokens.length;
    tokens.push(`<code class="vc-inline-code">${vcEscapeHtml(c)}</code>`);
    return `@@VCCODE_${i}@@`;
  });
  s = vcEscapeHtml(s);
  s = s.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, lbl, url) => `<a href="${url}" target="_blank" rel="noopener noreferrer" style="color:#38bdf8;text-decoration:underline;">${lbl}</a>`);
  s = s.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  s = s.replace(/(^|[^\*])\*([^\s\*][^*]*?)\*(?!\*)/g, "$1<em>$2</em>");
  s = s.replace(/@@VCCODE_(\d+)@@/g, (_, i) => tokens[Number(i)] || "");
  return s;
}

function vcStripMarkdown(text) {
  return String(text || "")
    .replace(/```[\w-]*\n?/g, "")
    .replace(/^#{1,4}\s+/gm, "")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .trim();
}

async function vcCopyText(rawText, label) {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(rawText);
      showAction(label || "Copied to clipboard");
      return;
    }
  } catch (_) {}
  if (window.VictorAndroid?.writeClipboard) {
    window.VictorAndroid.writeClipboard(String(rawText || ""));
    showAction(label || "Copied to Android clipboard");
    return;
  }
  showAction("Clipboard unavailable", "error");
}

async function vcCopyRich(rawText, htmlNode) {
  try {
    if (window.ClipboardItem && navigator.clipboard.write) {
      const item = new window.ClipboardItem({
        "text/html": new Blob([htmlNode.innerHTML], { type: "text/html" }),
        "text/plain": new Blob([vcStripMarkdown(rawText)], { type: "text/plain" }),
      });
      await navigator.clipboard.write([item]);
      showAction("Copied Rich Formatted Response");
      return;
    }
  } catch (_) {}
  await vcCopyText(vcStripMarkdown(rawText), "Copied Clean Text");
}

function vcRenderGraphicalBody(rawText) {
  const root = document.createElement("div");
  root.className = "vc-rich-body";
  const parts = String(rawText || "").split(/(```[\s\S]*?```)/g);

  for (const part of parts) {
    if (!part || !part.trim()) continue;
    if (part.startsWith("```") && part.endsWith("```")) {
      const inner = part.slice(3, -3);
      const nl = inner.indexOf("\n");
      const lang = (nl > -1 ? inner.slice(0, nl).trim() : "") || "code";
      const code = (nl > -1 ? inner.slice(nl + 1) : inner).trimEnd();
      const card = document.createElement("div");
      card.className = "vc-code-card";
      const hdr = document.createElement("div");
      hdr.className = "vc-code-hdr";
      hdr.innerHTML = `<span>${vcEscapeHtml(lang.toUpperCase())} · ${code.split("\n").length} lines</span>`;
      const btns = document.createElement("span");
      btns.style.display = "flex";
      btns.style.gap = "5px";
      const cBtn = document.createElement("button");
      cBtn.type = "button";
      cBtn.className = "vc-util-btn";
      cBtn.textContent = "Copy Code";
      cBtn.onclick = () => void vcCopyText(code, `Copied ${lang} block`);
      const oBtn = document.createElement("button");
      oBtn.type = "button";
      oBtn.className = "vc-util-btn";
      oBtn.textContent = "1-Line";
      oBtn.onclick = () => void vcCopyText(code.replace(/\s*\n\s*/g, " ; "), "Copied 1-line command");
      btns.append(cBtn, oBtn);
      hdr.appendChild(btns);
      const pre = document.createElement("pre");
      pre.textContent = code;
      card.append(hdr, pre);
      root.appendChild(card);
      continue;
    }

    const lines = part.replace(/\r\n/g, "\n").split("\n");
    let bullets = [];
    let kpis = [];
    let inTable = false;
    let tableRows = [];

    const flushBullets = () => {
      if (!bullets.length) return;
      const ul = document.createElement("ul");
      ul.className = "vc-insight-list";
      ul.innerHTML = bullets.map(b => `<li>${vcInlineHtml(b)}</li>`).join("");
      root.appendChild(ul);
      bullets = [];
    };
    const flushKpis = () => {
      if (!kpis.length) return;
      const grid = document.createElement("div");
      grid.className = "vc-kpi-grid";
      grid.innerHTML = kpis.map(k => `<div class="vc-kpi-chip"><span>${vcEscapeHtml(k.k)}</span><strong>${vcInlineHtml(k.v)}</strong></div>`).join("");
      root.appendChild(grid);
      kpis = [];
    };
    const flushTable = () => {
      if (!inTable || !tableRows.length) return;
      const tbl = document.createElement("table");
      tbl.className = "vc-table";
      const thead = tableRows[0];
      const body = tableRows.slice(1);
      tbl.innerHTML = `<thead><tr>${thead.map(c => `<th>${vcInlineHtml(c)}</th>`).join("")}</tr></thead><tbody>${body.map(r => `<tr>${r.map(c => `<td>${vcInlineHtml(c)}</td>`).join("")}</tr>`).join("")}</tbody>`;
      root.appendChild(tbl);
      inTable = false;
      tableRows = [];
    };

    for (let i = 0; i < lines.length; i++) {
      const t = lines[i].trim();
      if (!t) { flushBullets(); flushKpis(); flushTable(); continue; }
      const hm = t.match(/^(#{1,4})\s+(.+)$/);
      if (hm) {
        flushBullets(); flushKpis(); flushTable();
        const h = document.createElement("div");
        h.className = `vc-heading lvl-${hm[1].length}`;
        h.innerHTML = vcInlineHtml(hm[2]);
        root.appendChild(h);
        continue;
      }
      if (/^\|.+\|$/.test(t)) {
        flushBullets(); flushKpis();
        const cells = t.slice(1, -1).split("|").map(c => c.trim());
        const next = (lines[i + 1] || "").trim();
        if (!inTable && /^\|[\s:|-]+\|$/.test(next)) { inTable = true; tableRows.push(cells); i++; continue; }
        inTable = true;
        tableRows.push(cells);
        continue;
      }
      flushTable();
      const callm = t.match(/^(CRITICAL|WARNING|ALERT|NOTE|TIP|SUCCESS)\s*[:\-]\s*(.+)$/i);
      if (callm) {
        flushBullets(); flushKpis();
        const tag = callm[1].toUpperCase();
        const cls = tag === "CRITICAL" ? "crit" : (tag === "WARNING" || tag === "ALERT") ? "warn" : tag === "SUCCESS" ? "ok" : "";
        const box = document.createElement("div");
        box.className = `vc-callout ${cls}`;
        box.innerHTML = `<strong>${vcEscapeHtml(tag)}:</strong> ${vcInlineHtml(callm[2])}`;
        root.appendChild(box);
        continue;
      }
      const kpim = t.match(/^([A-Za-z][A-Za-z0-9 /_-]{2,26})\s*:\s*(.{1,70})$/);
      if (kpim && !/^https?$/i.test(kpim[1])) {
        flushBullets();
        kpis.push({ k: kpim[1].trim(), v: kpim[2].trim() });
        continue;
      }
      flushKpis();
      const bm = t.match(/^(?:[-*+]|\d+[.)])\s+(.+)$/);
      if (bm) { bullets.push(bm[1]); continue; }
      flushBullets();
      const p = document.createElement("p");
      p.style.margin = "4px 0";
      p.innerHTML = vcInlineHtml(t);
      root.appendChild(p);
    }
    flushBullets(); flushKpis(); flushTable();
  }
  return root;
}

function appendVictorChatEntry(entry) {
  const stream = $("victor-chat-stream");
  if (!stream) return;
  const role = entry.role === "user" ? "user" : "assistant";
  const text = String(entry.text || "").trim();
  if (!text) return;

  // Skip short transient status strings so the single chat interval stays clean
  const transient = /^(initializing|listening|thinking|processing|ready when you are\.?|executing:\s.*)$/i;
  if (role === "assistant" && transient.test(text)) return;

  const key = `${role}|${text}`;
  if (key === lastChatKey) return;
  lastChatKey = key;

  const ts = entry.timestamp || new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  chatEntries.push({ role, text, timestamp: ts, provider: entry.provider || state.provider });

  const card = document.createElement("article");
  card.className = `vc-msg ${role}`;
  const hdr = document.createElement("div");
  hdr.className = "vc-msg-hdr";
  hdr.innerHTML = `<span class="vc-role-pill">${role === "user" ? "YOU" : "VICTOR"}</span><span class="vc-meta-chip">${vcEscapeHtml(ts)}${role === "assistant" && entry.provider ? ` · ${vcEscapeHtml(String(entry.provider).toUpperCase())}` : ""}</span>`;

  const copyBar = document.createElement("div");
  copyBar.className = "vc-copy-bar";

  const bodyEl = role === "assistant" ? vcRenderGraphicalBody(text) : (() => {
    const p = document.createElement("div");
    p.className = "vc-rich-body";
    p.textContent = text;
    return p;
  })();

  if (role === "assistant") {
    const bTxt = document.createElement("button");
    bTxt.type = "button"; bTxt.className = "vc-util-btn"; bTxt.textContent = "Copy Text";
    bTxt.onclick = () => void vcCopyText(vcStripMarkdown(text), "Copied Clean Text");
    const bMd = document.createElement("button");
    bMd.type = "button"; bMd.className = "vc-util-btn"; bMd.textContent = "Copy MD";
    bMd.onclick = () => void vcCopyText(text, "Copied Markdown");
    const bRich = document.createElement("button");
    bRich.type = "button"; bRich.className = "vc-util-btn"; bRich.textContent = "Copy Rich";
    bRich.onclick = () => void vcCopyRich(text, bodyEl);
    copyBar.append(bTxt, bMd, bRich);
  } else {
    const bCopy = document.createElement("button");
    bCopy.type = "button"; bCopy.className = "vc-util-btn"; bCopy.textContent = "Copy";
    bCopy.onclick = () => void vcCopyText(text, "Copied Prompt");
    const bReuse = document.createElement("button");
    bReuse.type = "button"; bReuse.className = "vc-util-btn"; bReuse.textContent = "Edit";
    bReuse.onclick = () => { const inp = $("command-input"); if (inp) { inp.value = text; inp.focus(); } };
    copyBar.append(bCopy, bReuse);
  }

  hdr.appendChild(copyBar);
  card.append(hdr, bodyEl);
  stream.appendChild(card);
  stream.scrollTop = stream.scrollHeight;
}

window.victorChatEvent = appendVictorChatEntry;

function connectBridge() {
  if (!window.qt?.webChannelTransport || typeof window.QWebChannel !== "function") {
    // The static preview is intentionally single-shot: Qt is either present
    // when the page loads or the local controls take over.
    applyState({ provider: "preview", link: "LOCAL" });
    return;
  }
  new window.QWebChannel(window.qt.webChannelTransport, (channel) => {
    bridge = channel.objects.victorBridge;
    window.victorBridge = bridge;
    bridge.getState((raw) => {
      try { applyState(JSON.parse(raw)); } catch (_) { /* Keep defaults. */ }
    });
    bridge.ready();
  });
}

connectBridge();
window.addEventListener("resize", () => applyState());

// Unified Chat Toolbar & Advanced Copy/Paste Wiring
$("paste-cmd-btn")?.addEventListener("click", async () => {
  try {
    let txt = "";
    if (navigator.clipboard?.readText) {
      txt = await navigator.clipboard.readText();
    } else if (window.VictorAndroid?.readClipboard) {
      txt = window.VictorAndroid.readClipboard() || "";
    }
    const inp = $("command-input");
    if (inp && txt) { inp.value = (inp.value ? inp.value + " " : "") + txt; inp.focus(); showAction("Pasted from clipboard"); return; }
  } catch (_) {
    if (window.VictorAndroid?.readClipboard) {
      const txt = window.VictorAndroid.readClipboard() || "";
      const inp = $("command-input");
      if (inp && txt) { inp.value = (inp.value ? inp.value + " " : "") + txt; inp.focus(); showAction("Pasted from Android clipboard"); return; }
    }
  }
  showAction("Clipboard paste empty or blocked", "error");
});
$("copy-latest-btn")?.addEventListener("click", () => {
  const last = [...chatEntries].reverse().find(c => c.role === "assistant");
  if (last) void vcCopyText(vcStripMarkdown(last.text), "Copied Latest VICTOR Reply");
});
$("copy-all-chat")?.addEventListener("click", () => {
  if (!chatEntries.length) return;
  const full = chatEntries.map(c => `[${c.timestamp}] ${c.role.toUpperCase()}:\n${c.text}`).join("\n\n---\n\n");
  void vcCopyText(full, `Copied ${chatEntries.length} messages`);
});
$("focus-chat-toggle")?.addEventListener("click", () => {
  document.body.classList.toggle("focus-chat");
  showAction(document.body.classList.contains("focus-chat") ? "FOCUS CHAT MODE" : "ORB LAYER BLENDED");
});
$("clear-chat-stream")?.addEventListener("click", () => {
  chatEntries.length = 0;
  lastChatKey = "";
  const stream = $("victor-chat-stream");
  if (stream) stream.replaceChildren();
  showAction("Chat Stream Cleared");
});
document.querySelectorAll("[data-quick-cmd]").forEach(btn => {
  btn.addEventListener("click", () => {
    const cmd = btn.getAttribute("data-quick-cmd") || "";
    const inp = $("command-input");
    if (inp && cmd) {
      inp.value = cmd;
      if (bridge && typeof bridge.sendText === "function") {
        appendVictorChatEntry({ role: "user", text: cmd });
        bridge.sendText(cmd);
        inp.value = "";
      } else {
        inp.focus();
      }
    }
  });
});
window.addEventListener("keydown", (event) => {
  if ((event.ctrlKey || event.metaKey) && event.shiftKey && event.key.toLowerCase() === "c") {
    const last = [...chatEntries].reverse().find(c => c.role === "assistant");
    if (last) { event.preventDefault(); void vcCopyText(vcStripMarkdown(last.text), "Copied Latest VICTOR Reply"); }
  }
});

// Welcome card on boot
appendVictorChatEntry({
  role: "assistant",
  provider: "VICTOR CORE",
  text: "### Virtual Intelligence Created to Outsmart Reality\nMode: Borderless Unified Interface\nTypography: Adaptive Graphical Cards\n- Direct **Text**, **Markdown**, **Rich HTML**, and **1-Line Code** copy-paste active.\n- Use `Ctrl+Shift+C` anytime to copy the latest response, or click a quick chip above."
});
