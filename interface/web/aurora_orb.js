/**
 * VICTOR Freefall Arc-Aurora Orb — ultra-graphical, mathematically symmetrical glass neural core.
 * VICTOR's precision glass neural sphere and holographic arc-core heart.
 * Pure Canvas2D, zero polygon wobble, zero off-center rings, HiDPI-crisp from 36px to 240px+.
 */

const BASE_PALETTES = {
  idle:        { core: [56, 189, 248],  mid: [14, 165, 233],  deep: [8, 47, 73],    rim: [186, 230, 253], inner: [103, 232, 249], accent: [129, 140, 248] },
  listening:   { core: [52, 211, 153],  mid: [16, 185, 129],  deep: [6, 78, 59],    rim: [167, 243, 208], inner: [45, 212, 191],  accent: [56, 189, 248]  },
  thinking:    { core: [167, 139, 250], mid: [124, 58, 237],  deep: [46, 16, 101],  rim: [221, 214, 254], inner: [232, 121, 249], accent: [56, 189, 248]  },
  speaking:    { core: [96, 165, 250],  mid: [37, 99, 235],   deep: [23, 37, 84],   rim: [219, 234, 254], inner: [56, 189, 248],  accent: [125, 211, 252] },
  paused:      { core: [251, 191, 36],  mid: [217, 119, 6],   deep: [120, 53, 15],  rim: [254, 243, 199], inner: [253, 224, 71],  accent: [251, 146, 60]  },
  approval:    { core: [251, 113, 133], mid: [225, 29, 72],   deep: [136, 19, 55],  rim: [254, 205, 211], inner: [253, 164, 175], accent: [251, 146, 60]  },
  hibernating: { core: [148, 163, 184], mid: [71, 85, 105],   deep: [15, 23, 42],   rim: [203, 213, 225], inner: [148, 163, 184], accent: [100, 116, 139] },
  offline:     { core: [248, 113, 113], mid: [185, 28, 28],   deep: [69, 10, 10],   rim: [254, 202, 202], inner: [248, 113, 113], accent: [251, 113, 133] },
};

// Arc theme shifts the idle/speaking core toward luminous gold + cyan
const ARC_OVERRIDES = {
  idle:     { core: [34, 211, 238], mid: [2, 132, 199],  deep: [8, 36, 64],   rim: [207, 250, 254], inner: [251, 191, 36], accent: [245, 158, 11] },
  speaking: { core: [56, 189, 248], mid: [14, 116, 144], deep: [12, 34, 58],  rim: [224, 242, 254], inner: [252, 211, 77], accent: [251, 191, 36] },
  thinking: { core: [251, 191, 36], mid: [217, 119, 6],  deep: [69, 26, 3],   rim: [254, 243, 199], inner: [56, 189, 248], accent: [34, 211, 238] },
};

// Deterministic micro-particles distributed symmetrically on a Fibonacci sphere
const PARTICLE_COUNT = 14;
const PARTICLES = Array.from({ length: PARTICLE_COUNT }, (_, i) => {
  const phi = Math.acos(1 - (2 * (i + 0.5)) / PARTICLE_COUNT);
  const theta = Math.PI * (1 + Math.sqrt(5)) * i;
  return { phi, theta, speed: 0.45 + (i % 3) * 0.18, radiusScale: 0.62 + (i % 4) * 0.06 };
});

const lerp = (a, b, t) => a + (b - a) * t;
const lerpRgb = (a, b, t) => [lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t)];
const rgba = (rgb, a) => `rgba(${Math.round(rgb[0])}, ${Math.round(rgb[1])}, ${Math.round(rgb[2])}, ${a})`;

export class AuroraOrb {
  constructor(canvas, options = {}) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d");
    this.state = options.initialState || "idle";
    this.theme = options.theme || "obsidian";
    this.audioLevel = 0;
    this.targetAudio = 0;
    this.t = 0;
    this.raf = null;
    this.size = 42;
    this.dpr = 1;

    const p = this._resolvePalette(this.state, this.theme);
    this.cur = {
      core: [...p.core],
      mid: [...p.mid],
      deep: [...p.deep],
      rim: [...p.rim],
      inner: [...p.inner],
      accent: [...p.accent],
    };

    this._resize = this._resize.bind(this);
    this._frame = this._frame.bind(this);
    this._resize();
    window.addEventListener("resize", this._resize);
  }

  _resolvePalette(state, theme) {
    if (theme === "arc" && ARC_OVERRIDES[state]) {
      return ARC_OVERRIDES[state];
    }
    return BASE_PALETTES[state] || BASE_PALETTES.idle;
  }

  _resize() {
    const dpr = Math.min(window.devicePixelRatio || 1, 2.5);
    const rect = this.canvas.getBoundingClientRect();
    const attrSide = Math.min(this.canvas.width || 42, this.canvas.height || 42) / (this.dpr || 1);
    const side = Math.max(32, Math.round(Math.min(rect.width || attrSide || 42, rect.height || attrSide || 42)));
    this.canvas.width = Math.round(side * dpr);
    this.canvas.height = Math.round(side * dpr);
    this.size = side;
    this.dpr = dpr;
  }

  refreshSize() {
    this._resize();
  }

  setState(nextState, level = 0) {
    this.state = BASE_PALETTES[nextState] ? nextState : "idle";
    this.targetAudio = Math.max(0, Math.min(1, Number(level) || 0));
  }

  setTheme(theme) {
    this.theme = theme || "obsidian";
  }

  start() {
    if (this.raf !== null) return;
    this._lastTs = performance.now();
    this.raf = requestAnimationFrame(this._frame);
  }

  stop() {
    if (this.raf !== null) {
      cancelAnimationFrame(this.raf);
      this.raf = null;
    }
    window.removeEventListener("resize", this._resize);
  }

  _frame(now) {
    const dt = Math.min(0.05, Math.max(0.001, (now - this._lastTs) / 1000));
    this._lastTs = now;
    const speed =
      this.state === "thinking" ? 2.15 :
      this.state === "speaking" ? 1.85 :
      this.state === "listening" ? 1.45 :
      this.state === "hibernating" ? 0.35 : 0.9;
    this.t += dt * speed;
    this.audioLevel = lerp(this.audioLevel, this.targetAudio, Math.min(1, dt * 11));

    const p = this._resolvePalette(this.state, this.theme);
    const mix = Math.min(1, dt * 6);
    for (const k of ["core", "mid", "deep", "rim", "inner", "accent"]) {
      this.cur[k] = lerpRgb(this.cur[k], p[k], mix);
    }

    this._draw();
    this.raf = requestAnimationFrame(this._frame);
  }

  _draw() {
    const { ctx, size, dpr, t, cur, audioLevel, state, theme } = this;
    const isLight = theme === "daylight";
    const isLarge = size >= 64;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, size, size);

    const cx = size / 2;
    const cy = size / 2;
    const baseR = size * (isLarge ? 0.275 : 0.295);
    const breath = state === "hibernating" ? 0.006 : 0.022;
    const pulse = Math.sin(t * 2.1) * breath + audioLevel * 0.055;
    const r = baseR * (1 + pulse);

    // 1. Symmetric outer ambient halo
    const auraR = size * 0.49;
    const aura = ctx.createRadialGradient(cx, cy, r * 0.45, cx, cy, auraR);
    aura.addColorStop(0, rgba(cur.core, (isLight ? 0.24 : 0.40) + audioLevel * 0.20));
    aura.addColorStop(0.50, rgba(cur.accent, isLight ? 0.10 : 0.16 + audioLevel * 0.08));
    aura.addColorStop(0.78, rgba(cur.mid, isLight ? 0.03 : 0.05));
    aura.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = aura;
    ctx.beginPath();
    ctx.arc(cx, cy, auraR, 0, Math.PI * 2);
    ctx.fill();

    // 2. Precision micro-degree reticle (precision holographic dial)
    const dialR = size * (isLarge ? 0.445 : 0.455);
    const tickCount = isLarge ? 60 : 24;
    const tickBaseAlpha = isLight ? 0.40 : 0.28;
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(t * (state === "thinking" ? 0.35 : 0.09));
    for (let i = 0; i < tickCount; i++) {
      const a = (i / tickCount) * Math.PI * 2;
      const major = i % (isLarge ? 5 : 6) === 0;
      const len = major ? size * 0.032 : size * 0.015;
      ctx.strokeStyle = rgba(major ? (isLight ? cur.mid : cur.rim) : cur.core, major ? tickBaseAlpha + 0.22 : tickBaseAlpha * 0.7);
      ctx.lineWidth = major ? Math.max(0.9, size * 0.014) : Math.max(0.6, size * 0.008);
      ctx.beginPath();
      ctx.moveTo(Math.cos(a) * (dialR - len), Math.sin(a) * (dialR - len));
      ctx.lineTo(Math.cos(a) * dialR, Math.sin(a) * dialR);
      ctx.stroke();
    }
    ctx.restore();

    // 3. Outer segmented counter-rotating Arc-Reactor collar rings
    const trackR = baseR * 1.29;
    const lw = Math.max(1.0, size * 0.022);
    ctx.strokeStyle = rgba(isLight ? cur.mid : cur.rim, isLight ? 0.24 : 0.16);
    ctx.lineWidth = Math.max(0.7, lw * 0.55);
    ctx.beginPath();
    ctx.arc(cx, cy, trackR, 0, Math.PI * 2);
    ctx.stroke();

    // Subtle counter-rotating dual segmented collar (always balanced 180°/120°)
    if (state !== "speaking" && state !== "paused" && state !== "approval") {
      ctx.lineCap = "round";
      const segs = state === "thinking" ? 3 : 2;
      const span = state === "thinking" ? Math.PI * 0.36 : Math.PI * 0.24;
      const speedMul = state === "thinking" ? 2.2 : 0.65;
      ctx.strokeStyle = rgba(isLight ? cur.mid : cur.rim, state === "thinking" ? 0.92 : 0.62);
      ctx.lineWidth = lw * (state === "thinking" ? 1.15 : 0.85);
      for (let i = 0; i < segs; i++) {
        const start = t * speedMul + (i * Math.PI * 2) / segs;
        ctx.beginPath();
        ctx.arc(cx, cy, trackR, start, start + span);
        ctx.stroke();
      }

      // Inner counter-rotating accent collar (gives true holographic depth on larger sizes)
      const innerCollarR = baseR * 1.14;
      ctx.strokeStyle = rgba(cur.accent, isLight ? 0.42 : 0.44);
      ctx.lineWidth = Math.max(0.7, size * 0.012);
      for (let i = 0; i < 4; i++) {
        const start = -t * 0.48 + i * (Math.PI / 2);
        ctx.beginPath();
        ctx.arc(cx, cy, innerCollarR, start, start + Math.PI * 0.18);
        ctx.stroke();
      }
    }

    // State-specific outer choreography
    if (state === "idle") {
      // 4 cardinal orbital beacon pips drifting symmetrically
      for (let i = 0; i < 4; i++) {
        const a = t * 0.38 + i * (Math.PI / 2);
        const px = cx + Math.cos(a) * trackR;
        const py = cy + Math.sin(a) * trackR;
        ctx.fillStyle = rgba(isLight ? cur.mid : cur.rim, 0.85);
        ctx.beginPath();
        ctx.arc(px, py, Math.max(1.0, size * 0.018), 0, Math.PI * 2);
        ctx.fill();
      }
    } else if (state === "listening") {
      // Twin concentric expanding sonar ripples
      for (let w = 0; w < 2; w++) {
        const wave = ((t * 0.65) + w * 0.5) % 1;
        const wr = lerp(baseR * 1.04, size * 0.475, wave);
        ctx.strokeStyle = rgba(cur.core, (1 - wave) * (isLight ? 0.72 : 0.68));
        ctx.lineWidth = lw * 0.85;
        ctx.beginPath();
        ctx.arc(cx, cy, wr, 0, Math.PI * 2);
        ctx.stroke();
      }
    } else if (state === "speaking") {
      // 36-bar symmetric radial audio equalizer spectrum halo
      const bars = isLarge ? 36 : 24;
      ctx.lineWidth = Math.max(1.0, size * 0.019);
      ctx.lineCap = "round";
      for (let i = 0; i < bars; i++) {
        const angle = (i / bars) * Math.PI * 2 - Math.PI / 2;
        const waveA = Math.abs(Math.sin(t * 4.8 + i * 0.5236));
        const waveB = Math.abs(Math.cos(t * 2.9 - i * 0.349));
        const amp = (waveA * 0.6 + waveB * 0.4) * (0.28 + audioLevel * 0.72);
        const r0 = baseR * 1.18;
        const r1 = r0 + size * (0.024 + amp * 0.075);
        ctx.strokeStyle = rgba(i % 2 === 0 ? cur.rim : cur.accent, isLight ? 0.88 : 0.86);
        ctx.beginPath();
        ctx.moveTo(cx + Math.cos(angle) * r0, cy + Math.sin(angle) * r0);
        ctx.lineTo(cx + Math.cos(angle) * r1, cy + Math.sin(angle) * r1);
        ctx.stroke();
      }
    } else if (state === "paused" || state === "approval") {
      // 4 crisp corner reticle brackets pulsing smoothly
      const alpha = 0.55 + 0.38 * Math.sin(t * 3.4);
      ctx.strokeStyle = rgba(cur.core, alpha);
      ctx.lineWidth = lw * 1.25;
      ctx.lineCap = "round";
      for (let i = 0; i < 4; i++) {
        const center = i * (Math.PI / 2) + Math.PI / 4;
        ctx.beginPath();
        ctx.arc(cx, cy, trackR, center - 0.30, center + 0.30);
        ctx.stroke();
      }
    }

    // 4. Exact circular volumetric glass sphere containment
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.clip();

    // Deep spherical abyss core gradient
    const baseGrad = ctx.createRadialGradient(cx, cy - r * 0.28, r * 0.04, cx, cy + r * 0.08, r * 1.18);
    baseGrad.addColorStop(0.0, rgba(cur.rim, 0.98));
    baseGrad.addColorStop(0.28, rgba(cur.core, 0.96));
    baseGrad.addColorStop(0.66, rgba(cur.mid, 0.98));
    baseGrad.addColorStop(1.0, rgba(cur.deep, 1.0));
    ctx.fillStyle = baseGrad;
    ctx.fillRect(cx - r, cy - r, r * 2, r * 2);

    // Symmetrical counter-rotating plasma aurora pools
    ctx.globalCompositeOperation = "lighter";
    const orbit = r * 0.30;
    for (let i = 0; i < 3; i++) {
      const ang = t * (i % 2 === 0 ? 1.05 : -0.82) + (i * Math.PI * 2) / 3;
      const fx = cx + Math.cos(ang) * orbit;
      const fy = cy + Math.sin(ang) * (orbit * 0.58) + r * 0.08;
      const poolColor = i === 0 ? cur.inner : i === 1 ? cur.accent : cur.rim;
      const fg = ctx.createRadialGradient(fx, fy, 0, fx, fy, r * 0.80);
      fg.addColorStop(0, rgba(poolColor, 0.42 + audioLevel * 0.20));
      fg.addColorStop(1, "rgba(0, 0, 0, 0)");
      ctx.fillStyle = fg;
      ctx.beginPath();
      ctx.arc(fx, fy, r * 0.80, 0, Math.PI * 2);
      ctx.fill();
    }

    // Symmetrical 3-axis harmonic neural ribbon weave inside the core
    const ribbonCount = 3;
    ctx.lineWidth = Math.max(0.75, size * 0.014);
    for (let k = 0; k < ribbonCount; k++) {
      const phase = t * 1.15 + (k * Math.PI * 2) / ribbonCount;
      const rx = r * (0.76 - k * 0.08);
      const ry = r * (0.28 + 0.14 * Math.sin(t * 0.9 + k * 1.7) + audioLevel * 0.12);
      ctx.save();
      ctx.translate(cx, cy);
      ctx.rotate((k * Math.PI) / ribbonCount + t * (k % 2 === 0 ? 0.38 : -0.32));
      ctx.strokeStyle = rgba(k === 1 ? cur.accent : cur.rim, 0.44 + audioLevel * 0.26);
      ctx.beginPath();
      ctx.ellipse(0, 0, rx, ry, 0, 0, Math.PI * 2);
      ctx.stroke();
      // Traveling energy spark on each orbital filament
      const sx = Math.cos(phase) * rx;
      const sy = Math.sin(phase) * ry;
      ctx.fillStyle = rgba(cur.rim, 0.92);
      ctx.beginPath();
      ctx.arc(sx, sy, Math.max(0.9, size * 0.017), 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    }

    // Deterministic 3D spherical micro-starlight particles
    for (const pt of PARTICLES) {
      const th = pt.theta + t * pt.speed * 0.65;
      const ph = pt.phi + Math.sin(t * 0.5 + pt.theta) * 0.15;
      const pr = r * pt.radiusScale;
      const x3 = Math.sin(ph) * Math.cos(th);
      const y3 = Math.cos(ph);
      const z3 = Math.sin(ph) * Math.sin(th); // depth [-1..1]
      const alpha = 0.18 + ((z3 + 1) / 2) * 0.62;
      const dotR = Math.max(0.6, size * (0.008 + ((z3 + 1) / 2) * 0.010));
      ctx.fillStyle = rgba(cur.rim, alpha);
      ctx.beginPath();
      ctx.arc(cx + x3 * pr, cy + y3 * pr, dotR, 0, Math.PI * 2);
      ctx.fill();
    }

    // Luminous inner Arc-Core iris singularity
    const irisR = r * (0.26 + Math.sin(t * 3.0) * 0.025 + audioLevel * 0.08);
    const irisGrad = ctx.createRadialGradient(cx, cy, 0, cx, cy, irisR * 1.9);
    irisGrad.addColorStop(0.0, "rgba(255, 255, 255, 0.96)");
    irisGrad.addColorStop(0.32, rgba(cur.inner, 0.90));
    irisGrad.addColorStop(0.68, rgba(cur.core, 0.35));
    irisGrad.addColorStop(1.0, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = irisGrad;
    ctx.beginPath();
    ctx.arc(cx, cy, irisR * 1.9, 0, Math.PI * 2);
    ctx.fill();

    // Precision concentric inner iris hairline ring
    ctx.strokeStyle = rgba(cur.rim, 0.72);
    ctx.lineWidth = Math.max(0.6, size * 0.010);
    ctx.beginPath();
    ctx.arc(cx, cy, irisR * 1.28, 0, Math.PI * 2);
    ctx.stroke();

    // Bottom internal caustic lens glow
    const bottomGlow = ctx.createRadialGradient(cx, cy + r * 0.80, 0, cx, cy + r * 0.80, r * 0.68);
    bottomGlow.addColorStop(0, rgba(cur.rim, 0.36));
    bottomGlow.addColorStop(1, "rgba(0, 0, 0, 0)");
    ctx.fillStyle = bottomGlow;
    ctx.beginPath();
    ctx.arc(cx, cy + r * 0.72, r * 0.68, 0, Math.PI * 2);
    ctx.fill();

    // Centered top dome glass specular highlight
    ctx.globalCompositeOperation = "source-over";
    const gloss = ctx.createRadialGradient(cx, cy - r * 0.45, r * 0.03, cx, cy - r * 0.38, r * 0.60);
    gloss.addColorStop(0, "rgba(255, 255, 255, 0.66)");
    gloss.addColorStop(0.45, "rgba(255, 255, 255, 0.14)");
    gloss.addColorStop(1, "rgba(255, 255, 255, 0)");
    ctx.fillStyle = gloss;
    ctx.beginPath();
    ctx.ellipse(cx, cy - r * 0.40, r * 0.58, r * 0.36, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.restore();

    // 5. Crisp Fresnel outer rim + subtle glass edge shadow
    const rimW = Math.max(0.85, size * 0.018);
    ctx.strokeStyle = rgba(isLight ? cur.mid : cur.rim, isLight ? 0.72 : 0.64);
    ctx.lineWidth = rimW;
    ctx.beginPath();
    ctx.arc(cx, cy, r - rimW * 0.5, 0, Math.PI * 2);
    ctx.stroke();

    // Secondary crisp specular edge arc on top half
    ctx.strokeStyle = "rgba(255, 255, 255, 0.52)";
    ctx.lineWidth = Math.max(0.6, rimW * 0.55);
    ctx.beginPath();
    ctx.arc(cx, cy, r - rimW * 0.85, -Math.PI * 0.78, -Math.PI * 0.22);
    ctx.stroke();
  }
}
