(function () {
  window.qt = window.qt || {};
  window.qt.webChannelTransport = window.qt.webChannelTransport || { send: function () {} };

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

  window.__victorPushState = function (rawJson) {
    try {
      const parsed = typeof rawJson === "string" ? JSON.parse(rawJson) : rawJson;
      if (typeof window.victorApplyState === "function") {
        window.victorApplyState(parsed);
      } else if (typeof window.__victorApplyAndroidState === "function") {
        window.__victorApplyAndroidState(parsed);
      }
    } catch (_) {}
  };

  // Inject compact mobile CSS rules inside Android WebView so Mini Orb & Dashboard fit phones cleanly.
  function injectMobileLayoutPolish() {
    if (document.getElementById("victor-android-mobile-css")) return;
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
      "  .plugin-grid, .domain-grid, .mini-dd-grid { grid-template-columns: 1fr !important; }",
      "  #drawer { max-height: 76vh !important; }",
      "}"
    ].join("\n");
    (document.head || document.documentElement).appendChild(style);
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
