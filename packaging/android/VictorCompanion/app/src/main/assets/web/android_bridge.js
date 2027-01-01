(function () {
  window.qt = window.qt || {};
  window.qt.webChannelTransport = window.qt.webChannelTransport || { send: function () {} };

  let lastLocked = false;
  let lastAutoManage = true;
  let lastWindowMode = "compact";

  function callAndroid(fn, ...args) {
    try {
      const target = window.VictorAndroid && window.VictorAndroid[fn];
      if (typeof target === "function") {
        return target.apply(window.VictorAndroid, args);
      }
    } catch (_) {}
    return undefined;
  }

  const bridgeProxy = {
    getState(cb) {
      try {
        const raw = callAndroid("getState") || "{}";
        if (typeof cb === "function") cb(raw);
      } catch (_) {
        if (typeof cb === "function") cb("{}");
      }
    },
    ready() {},
    sendText(text) { callAndroid("sendText", String(text || "")); },
    toggleMute() { callAndroid("toggleMute"); },
    interrupt() { callAndroid("interrupt"); },
    wakeUp() { callAndroid("startVoiceCapture"); },
    hibernate() { callAndroid("interrupt"); },
    sleepFor() {},
    setSpokenLanguage() {},
    hideWindow() { callAndroid("setWindowMode", "hidden"); },
    setWindowMode(mode) { callAndroid("setWindowMode", String(mode || "compact")); },
    setAlwaysOnTop(enabled) { callAndroid("setAlwaysOnTop", Boolean(enabled)); },
    setAutonomyMode(mode) { callAndroid("setAutonomyMode", String(mode || "autopilot")); },
    runVictorBriefing() { callAndroid("runVictorBriefing"); },
    saveApiKey(keyName, val) { callAndroid("saveApiKey", String(keyName || ""), String(val || "")); },
    setVoiceProfile(profile) { callAndroid("setVoiceProfile", String(profile || "optimus_prime")); },
    calibrateMicrophone() { callAndroid("calibrateMicrophone"); },
    startVoiceCapture() { callAndroid("startVoiceCapture"); },
    toggleHandsFree() { callAndroid("toggleHandsFree"); },
    toggleFloatingOrb() { callAndroid("toggleFloatingOrb"); },
    setOrbLocked(locked) { callAndroid("setOrbLocked", Boolean(locked)); },
    centerOrb() { callAndroid("centerOrb"); },
    setAutoManage(enabled) { callAndroid("setAutoManage", Boolean(enabled)); },
    openSystemAccessAudit() { callAndroid("openSystemAccessAudit"); },
    openSetup() { callAndroid("openSetup"); },
    setTheme() {},
    setActionSpeed() {},
    setFocusMode() {},
    togglePlugin() {},
    setPluginPolicy() {},
    saveCustomInstructions() {},
    addDotGoal() {},
    answerDotQuestion() {},
    clearOverlay() {},
    ackUsagePause() {},
    approveAction() {},
    approveActionPersistent() {},
    rejectAction() {},
    quit() { callAndroid("setWindowMode", "hidden"); }
  };

  function updateFullscreenControls(state) {
    const dock = document.getElementById("victor-fs-orb-dock");
    if (!dock) return;
    if (typeof state.orb_locked === "boolean") lastLocked = state.orb_locked;
    if (typeof state.auto_manage === "boolean") lastAutoManage = state.auto_manage;
    const isFull = state.window_mode === "orb_window" || document.body.dataset.view === "orb_window";
    dock.style.display = isFull ? "flex" : "none";
    const lockBtn = document.getElementById("vfs-lock-btn");
    if (lockBtn) lockBtn.textContent = lastLocked ? "UNLOCK ORB" : "LOCK ORB";
    const autoBtn = document.getElementById("vfs-auto-btn");
    if (autoBtn) autoBtn.textContent = lastAutoManage ? "AUTO ON" : "AUTO OFF";
  }

  window.__victorPushState = function (rawJson) {
    try {
      const parsed = typeof rawJson === "string" ? JSON.parse(rawJson) : rawJson;
      if (parsed && parsed.window_mode && parsed.window_mode !== lastWindowMode) {
        lastWindowMode = parsed.window_mode;
        if (parsed.window_mode === "expanded_pill" && typeof window.victorOpenTab === "function") {
          document.body.dataset.view = "pill";
          window.victorOpenTab("chat");
        } else if (parsed.window_mode === "compact" && typeof window.victorSetView === "function") {
          window.victorSetView("pill");
        } else if (parsed.window_mode === "orb_window" && typeof window.victorSetView === "function") {
          window.victorSetView("orb_window");
        }
      }
      if (typeof window.victorApplyState === "function") {
        window.victorApplyState(parsed);
      } else if (typeof window.__victorApplyAndroidState === "function") {
        window.__victorApplyAndroidState(parsed);
      }
      updateFullscreenControls(parsed || {});
    } catch (_) {}
  };

  function injectMobileLayoutPolish() {
    if (!document.getElementById("victor-android-mobile-css")) {
      const style = document.createElement("style");
      style.id = "victor-android-mobile-css";
      style.textContent = [
        "@media (max-width: 560px) {",
        "  body { padding: 6px !important; }",
        "  #shell-root { max-width: 100% !important; }",
        "  #floating-pill { flex-wrap: wrap !important; border-radius: 20px !important; padding: 8px 10px !important; gap: 6px !important; }",
        "  #pill-center { min-width: 160px !important; flex: 1 1 auto !important; }",
        "  .pill-actions { width: 100% !important; justify-content: flex-end !important; flex-wrap: wrap !important; gap: 4px !important; }",
        "  #studio-layout { grid-template-columns: 1fr !important; }",
        "  .studio-config-grid { grid-template-columns: 1fr 1fr !important; gap: 8px !important; }",
        "  .setting-box { min-width: 0 !important; padding: 8px !important; box-sizing: border-box !important; overflow: hidden !important; }",
        "  .seg-row, .banner-btns { flex-wrap: wrap !important; gap: 4px !important; }",
        "  .studio-config-grid .seg-btn, .studio-config-grid .chip-btn { font-size: 10.5px !important; padding: 5px 7px !important; }",
        "  .plugin-grid, .domain-grid, .mini-dd-grid { grid-template-columns: 1fr !important; }",
        "  #drawer { max-height: 76vh !important; }",
        "}",
        "body[data-view=\"orb_window\"] { padding: 0 !important; background: radial-gradient(circle at 50% 42%, #0c2640 0%, #050a12 68%) !important; min-height: 100vh !important; }",
        "body[data-view=\"orb_window\"] #shell-root { max-width: 100% !important; min-height: 100vh !important; display: flex !important; align-items: center !important; justify-content: center !important; }",
        "body[data-view=\"orb_window\"] #orb-studio { width: 100vw !important; min-height: 100vh !important; border: none !important; border-radius: 0 !important; background: transparent !important; display: flex !important; flex-direction: column !important; justify-content: center !important; align-items: center !important; padding: 20px 16px 88px !important; box-sizing: border-box !important; }",
        "body[data-view=\"orb_window\"] #studio-orb { width: min(76vw, 320px) !important; height: min(76vw, 320px) !important; margin: 0 auto !important; }",
        "#victor-fs-orb-dock { position: fixed; left: 12px; right: 12px; bottom: 18px; display: none; flex-wrap: wrap; justify-content: center; gap: 8px; z-index: 9999; }",
        "#victor-fs-orb-dock button { border: 1px solid rgba(56,189,248,0.45); background: rgba(7,18,32,0.88); color: #e0f2fe; font-size: 11px; font-weight: 700; padding: 9px 12px; border-radius: 999px; letter-spacing: 0.04em; backdrop-filter: blur(10px); }"
      ].join("\n");
      (document.head || document.documentElement).appendChild(style);
    }

    if (!document.getElementById("victor-fs-orb-dock")) {
      const dock = document.createElement("div");
      dock.id = "victor-fs-orb-dock";
      const buttons = [
        ["MIC", () => callAndroid("startVoiceCapture")],
        ["HF", () => callAndroid("toggleHandsFree")],
        ["LOCK ORB", () => callAndroid("setOrbLocked", !lastLocked), "vfs-lock-btn"],
        ["TOP ORB", () => callAndroid("toggleFloatingOrb")],
        ["AUTO ON", () => callAndroid("setAutoManage", !lastAutoManage), "vfs-auto-btn"],
        ["DASH", () => callAndroid("setWindowMode", "expanded_pill")]
      ];
      buttons.forEach(([label, handler, id]) => {
        const b = document.createElement("button");
        b.type = "button";
        b.textContent = label;
        if (id) b.id = id;
        b.addEventListener("click", handler);
        dock.appendChild(b);
      });
      document.body.appendChild(dock);
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", injectMobileLayoutPolish);
  } else {
    injectMobileLayoutPolish();
  }

  window.QWebChannel = function (_transport, callback) {
    setTimeout(function () {
      if (typeof callback === "function") {
        callback({ objects: { victorBridge: bridgeProxy } });
      }
    }, 0);
  };
})();
