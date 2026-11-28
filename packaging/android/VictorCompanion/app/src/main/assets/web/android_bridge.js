(function () {
  window.qt = window.qt || {};
  window.qt.webChannelTransport = window.qt.webChannelTransport || { send: function () {} };

  const bridgeProxy = {
    getState(cb) {
      try {
        const raw = window.VictorAndroid ? window.VictorAndroid.getState() : "{}";
        if (typeof cb === "function") cb(raw);
      } catch (e) {
        if (typeof cb === "function") cb("{}");
      }
    },
    ready() {},
    sendText(text) {
      window.VictorAndroid?.sendText(String(text || ""));
    },
    toggleMute() {
      window.VictorAndroid?.toggleMute();
    },
    interrupt() {
      window.VictorAndroid?.interrupt();
    },
    wakeUp() {},
    hibernate() {},
    sleepFor() {},
    setSpokenLanguage() {},
    hideWindow() {
      window.VictorAndroid?.setWindowMode("hidden");
    },
    setWindowMode(mode) {
      window.VictorAndroid?.setWindowMode(String(mode || "compact"));
    },
    setVoiceProfile(profile) {
      window.VictorAndroid?.setVoiceProfile(String(profile || "optimus_prime"));
    },
    calibrateMicrophone() {
      window.VictorAndroid?.calibrateMicrophone();
    },
    approveAction() {},
    approveActionPersistent() {},
    rejectAction() {},
    quit() {}
  };

  window.__victorPushState = function (rawJson) {
    try {
      const parsed = JSON.parse(rawJson);
      if (typeof window.__victorApplyAndroidState === "function") {
        window.__victorApplyAndroidState(parsed);
      }
    } catch (_) {}
  };

  window.QWebChannel = function (_transport, callback) {
    setTimeout(function () {
      if (typeof callback === "function") {
        callback({ objects: { victorBridge: bridgeProxy } });
      }
    }, 0);
  };
})();
