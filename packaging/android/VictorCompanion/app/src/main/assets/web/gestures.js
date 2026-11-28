/**
 * VICTOR hand-gesture controller (MediaPipe tasks-vision HandLandmarker).
 *
 * The WASM/model assets load lazily from CDN on first activation, so the orb
 * still runs when gestures are off, and every failure path leaves the camera
 * stream stopped. Pinch hysteresis: one pinched hand spins the orb, two
 * pinched hands zoom by spreading apart or together. Public API is unchanged
 * from the previous controller so app.js integration is identical.
 */
const WASM_CDN = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.35/wasm";
const MODEL_URL = "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task";
const VISION_MODULE = "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.35/vision_bundle.mjs";

// MediaPipe hand landmark indices.
const WRIST = 0;
const THUMB_TIP = 4;
const INDEX_TIP = 8;
const MIDDLE_MCP = 9;

// Pinch hysteresis: thumb-index distance relative to hand size.
const PINCH_ON = 0.32;
const PINCH_OFF = 0.45;
const ROTATE_SPEED = 5;
const MAX_ROTATE_DELTA = 0.12;
const MIN_ZOOM_DELTA = 0.008;
const MIN_FRAME_INTERVAL = 1000 / 24;

// Full-hand skeleton connections for the cyan overlay.
const HAND_CONNECTIONS = [
  [0, 1], [1, 2], [2, 3], [3, 4],
  [0, 5], [5, 6], [6, 7], [7, 8],
  [0, 9], [9, 10], [10, 11], [11, 12],
  [0, 13], [13, 14], [14, 15], [15, 16],
  [0, 17], [17, 18], [18, 19], [19, 20],
  [5, 9], [9, 13], [13, 17],
];

function distance(a, b) {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

export class VictorGestureController {
  constructor(options = {}) {
    this.videoElement = options.videoElement;
    this.canvasElement = options.canvasElement;
    this.onRotate = options.onRotate || (() => {});
    this.onZoom = options.onZoom || (() => {});
    this.onStatus = options.onStatus || (() => {});
    this.onState = options.onState || (() => {});
    this.onGesture = options.onGesture || (() => {});
    this.vision = null;
    this.landmarker = null;
    this.stream = null;
    this.rafId = 0;
    this.isActive = false;
    this.isStarting = false;
    this.processing = false;
    this.lastVideoTime = -1;
    this.lastProcessAt = 0;
    this.startToken = 0;
    this.handStates = new Map();
    this.previousMode = "idle";
    this.previousSpinGrab = null;
    this.previousZoomDistance = null;
    this.lastStatus = { hands: 0, mode: "idle" };
  }

  async start() {
    if (this.isActive || this.isStarting) return;
    if (!this.videoElement || !this.canvasElement) throw new Error("Gesture preview elements are unavailable.");
    if (!navigator.mediaDevices?.getUserMedia) throw new Error("Camera capture is unavailable in this WebView.");

    this.isStarting = true;
    const token = ++this.startToken;
    this.onState("starting");
    this.onStatus({ hands: 0, mode: "idle" });
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480, facingMode: "user" }, audio: false });
      if (token !== this.startToken) { this.stream.getTracks().forEach((t) => t.stop()); this.stream = null; return; }
      this.videoElement.srcObject = this.stream;
      await this.videoElement.play();
      if (token !== this.startToken) return;

      await this.loadLandmarker();
      if (token !== this.startToken) return;

      this.isActive = true;
      this.isStarting = false;
      this.onState("on");
      this.onStatus({ hands: 0, mode: "idle" });
      this.loop();
    } catch (error) {
      if (token !== this.startToken) { this.cleanup(); return; }
      this.isStarting = false;
      this.cleanup();
      this.onState("error");
      throw error;
    }
  }

  async loadLandmarker() {
    if (!this.vision) {
      this.vision = await import(/* @vite-ignore */ VISION_MODULE);
    }
    const { FilesetResolver, HandLandmarker } = this.vision;
    const fileset = await FilesetResolver.forVisionTasks(WASM_CDN);
    const baseOptions = { modelAssetPath: MODEL_URL, delegate: "GPU" };
    const options = {
      baseOptions,
      runningMode: "VIDEO",
      numHands: 2,
      minHandDetectionConfidence: 0.6,
      minHandPresenceConfidence: 0.6,
      minTrackingConfidence: 0.6,
    };
    try {
      this.landmarker = await HandLandmarker.createFromOptions(fileset, options);
    } catch (_) {
      // Some browsers/GPUs reject the GPU delegate — fall back to CPU.
      this.landmarker = await HandLandmarker.createFromOptions(fileset, {
        ...options,
        baseOptions: { ...baseOptions, delegate: "CPU" },
      });
    }
  }

  stop() {
    this.startToken++;
    this.cleanup();
    this.onState("off");
    this.emitStatus({ hands: 0, mode: "idle" });
  }

  cleanup() {
    this.isActive = false;
    this.isStarting = false;
    cancelAnimationFrame(this.rafId);
    this.rafId = 0;
    if (this.landmarker?.close) {
      try { this.landmarker.close(); } catch (_) { /* MediaPipe may already be closed. */ }
    }
    this.landmarker = null;
    this.stream?.getTracks().forEach((track) => track.stop());
    this.stream = null;
    if (this.videoElement) {
      this.videoElement.pause();
      this.videoElement.srcObject = null;
    }
    this.handStates.clear();
    this.previousMode = "idle";
    this.previousSpinGrab = null;
    this.previousZoomDistance = null;
    this.lastVideoTime = -1;
    this.lastProcessAt = 0;
    const context = this.canvasElement?.getContext("2d");
    if (context && this.canvasElement) context.clearRect(0, 0, this.canvasElement.width, this.canvasElement.height);
  }

  loop = () => {
    if (!this.isActive) return;
    this.rafId = requestAnimationFrame(this.loop);
    if (!this.landmarker || !this.videoElement || this.videoElement.readyState < 2 || this.processing) return;
    if (this.videoElement.currentTime === this.lastVideoTime) return;
    const now = typeof performance !== "undefined" ? performance.now() : Date.now();
    if (now - this.lastProcessAt < MIN_FRAME_INTERVAL) return;
    this.lastProcessAt = now;
    this.lastVideoTime = this.videoElement.currentTime;
    this.processing = true;
    try {
      const result = this.landmarker.detectForVideo(this.videoElement, now);
      this.onResults(result);
    } catch (_) {
      // A transient detection error must not tear down the session.
    } finally {
      this.processing = false;
    }
  };

  onResults(results) {
    if (!this.isActive || !this.canvasElement) return;
    const landmarks = results.landmarks || [];
    const handedness = (results.handedness || []).map((h) => h?.[0]?.categoryName ?? "?");
    const canvas = this.canvasElement;
    const width = this.videoElement.videoWidth || 640;
    const height = this.videoElement.videoHeight || 480;
    // Keep the backing store tied to the camera's real frame, not its CSS size.
    if (canvas.width !== width) canvas.width = width;
    if (canvas.height !== height) canvas.height = height;
    const context = canvas.getContext("2d");
    if (context) {
      context.clearRect(0, 0, canvas.width, canvas.height);
      this.drawOverlay(context, landmarks, canvas.width, canvas.height);
    }
    this.processHands(landmarks, handedness);
  }


  processHands(landmarks, labels) {
    const pinched = [];
    const seen = new Set();
    landmarks.forEach((landmark, index) => {
      const label = labels[index] || `hand-${index}`;
      seen.add(label);
      const scale = distance(landmark[WRIST], landmark[MIDDLE_MCP]);
      if (scale < 1e-6) return;
      const pinchRatio = distance(landmark[THUMB_TIP], landmark[INDEX_TIP]) / scale;
      // Mirrored so hand-right = screen-right from the user's perspective.
      const raw = { x: 1 - (landmark[THUMB_TIP].x + landmark[INDEX_TIP].x) / 2, y: (landmark[THUMB_TIP].y + landmark[INDEX_TIP].y) / 2 };
      let state = this.handStates.get(label);
      if (!state) state = { pinching: false, grab: raw };
      if (state.pinching && pinchRatio > PINCH_OFF) state.pinching = false;
      else if (!state.pinching && pinchRatio < PINCH_ON) state.pinching = true;
      state.grab = { x: state.grab.x + (raw.x - state.grab.x) * 0.4, y: state.grab.y + (raw.y - state.grab.y) * 0.4 };
      this.handStates.set(label, state);
      if (state.pinching) pinched.push(state.grab);
    });
    [...this.handStates.keys()].forEach((key) => { if (!seen.has(key)) this.handStates.delete(key); });
    const mode = pinched.length >= 2 ? "zoom" : pinched.length === 1 ? "spin" : "idle";
    if (mode !== this.previousMode) {
      this.previousSpinGrab = null;
      this.previousZoomDistance = null;
      this.previousMode = mode;
      this.onGesture(mode);
    }
    if (mode === "spin") {
      const grab = pinched[0];
      if (this.previousSpinGrab) {
        const dx = grab.x - this.previousSpinGrab.x;
        const dy = grab.y - this.previousSpinGrab.y;
        const boundedX = Math.max(-MAX_ROTATE_DELTA, Math.min(MAX_ROTATE_DELTA, dx));
        const boundedY = Math.max(-MAX_ROTATE_DELTA, Math.min(MAX_ROTATE_DELTA, dy));
        if (Math.abs(boundedX) > 0.003 || Math.abs(boundedY) > 0.003) this.onRotate(boundedX * ROTATE_SPEED, boundedY * ROTATE_SPEED);
      }
      this.previousSpinGrab = grab;
    } else if (mode === "zoom") {
      const currentDistance = distance(pinched[0], pinched[1]);
      if (this.previousZoomDistance && Math.abs(currentDistance - this.previousZoomDistance) > MIN_ZOOM_DELTA && currentDistance > 1e-4) {
        this.onZoom(Math.min(1.1, Math.max(0.9, this.previousZoomDistance / currentDistance)));
      }
      this.previousZoomDistance = currentDistance;
    }
    this.emitStatus({ hands: landmarks.length, mode });
  }

  emitStatus(status) {
    if (status.hands === this.lastStatus.hands && status.mode === this.lastStatus.mode) return;
    this.lastStatus = status;
    this.onStatus(status);
  }

  drawOverlay(context, landmarks, width, height) {
    landmarks.forEach((landmark) => {
      const scale = distance(landmark[WRIST], landmark[MIDDLE_MCP]);
      const pinched = scale > 1e-6 && distance(landmark[THUMB_TIP], landmark[INDEX_TIP]) / scale < PINCH_ON;
      context.lineWidth = pinched ? 2 : 1;
      context.strokeStyle = pinched ? "#b9f6ff" : "rgba(34,217,238,0.6)";
      context.shadowColor = "#22d9ee";
      context.shadowBlur = 8;
      HAND_CONNECTIONS.forEach(([from, to]) => {
        context.beginPath();
        context.moveTo((1 - landmark[from].x) * width, landmark[from].y * height);
        context.lineTo((1 - landmark[to].x) * width, landmark[to].y * height);
        context.stroke();
      });
      context.fillStyle = pinched ? "#b9f6ff" : "rgba(34,217,238,0.8)";
      landmark.forEach((point) => {
        context.beginPath();
        context.arc((1 - point.x) * width, point.y * height, pinched ? 3.5 : 2, 0, Math.PI * 2);
        context.fill();
      });
      context.shadowBlur = 0;
    });
  }
}

