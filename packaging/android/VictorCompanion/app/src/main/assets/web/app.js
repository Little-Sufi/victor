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
  const isLargeViewport = window.innerWidth >= 800 && window.innerHeight >= 550;
  const expanded = ["expanded", "maximized", "windowed"].includes(state.window_mode) && isLargeViewport;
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
