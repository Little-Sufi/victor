/* VICTOR Advanced Neural Quantum Core & Boundary-Less Perfect Energy Orb.
 * Interactive black & cyan reactive holographic sphere:
 * - Central high-energy pulsing plasma core with audio-reactive displacement
 * - Multi-tiered seamless spherical Fresnel aura & volumetric corona glow
 * - Isotropic 3D spherical quantum particle halo with harmonic vortex dynamics
 * - Expanding spherical acoustic shockwaves & state-responsive chromatic shifts
 * - Completely boundary-less: zero square boxes, zero borders, zero wireframes, zero planetary orbits
 * - 100% backward-compatible OrbSceneApi for app.js and Qt bridge
 */
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

export type OrbStatus = "idle" | "listening" | "processing" | "speaking" | "offline";

export interface OrbSceneApi {
  rotateBy(theta: number, phi: number): void;
  zoomBy(factor: number): void;
  zoomIn(): void;
  zoomOut(): void;
  resetView(): void;
  setStatus(status: OrbStatus): void;
  setDynamics(speed: number, pulse: number, audio: boolean): void;
  setPresentation(expanded: boolean): void;
  setAudioLevel(level: number): void;
  getCameraDistance(): number;
  getCameraPosition(): { x: number; y: number; z: number };
  getDiagnostics(): { expanded: boolean; satellites: number; draws: number; frames: number; contextLost: boolean };
  dispose(): void;
}

// ═════════ THEME COLOR PALETTE (Pure Dark Cyan Cybernetic Energy) ═════════
const CYAN_HOT = 0x00c4d4;       // Luminous deep cyan (#00c4d4)
const CYAN_ICE = 0xb2ebf2;       // Luminous cyan highlight core (#b2ebf2)
const CYAN_GLOW = 0x00e5ff;      // Emissive corona glow (#00e5ff)
const CYAN_MID = 0x008b8b;       // Deep cyan structural mid-tone (#008b8b)
const CYAN_DARK = 0x00363a;      // Dark cyan structure & telemetry (#00363a)
const EMERALD_CYAN = 0x00c9a7;   // Luminous teal/cyan affirmative pulse (#00c9a7)
const VIOLET_CYAN = 0x228899;    // Processing state shift

export function createOrbScene(container: HTMLElement): OrbSceneApi {
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(50, 1, 0.1, 800);
  camera.position.set(0, 2.0, 5.2);

  // Pure transparent alpha renderer — zero square borders or black rectangular background
  const renderer = new THREE.WebGLRenderer({
    alpha: true,
    antialias: true,
    powerPreference: "high-performance",
    premultipliedAlpha: false,
  });
  renderer.setClearColor(0x000000, 0);
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.15;
  container.appendChild(renderer.domElement);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.enableDamping = true;
  controls.dampingFactor = 0.08;
  controls.enablePan = false;
  controls.rotateSpeed = 0.85;
  controls.zoomSpeed = 1.25;
  controls.minDistance = 2.4;
  controls.maxDistance = 22.0;

  const root = new THREE.Group();
  scene.add(root);

  // ═════════ PROCEDURAL TEXTURE GENERATORS ═════════
  const createCoronaGlowTexture = () => {
    const c = document.createElement("canvas");
    c.width = c.height = 512;
    const ctx = c.getContext("2d");
    if (ctx) {
      const g = ctx.createRadialGradient(256, 256, 0, 256, 256, 256);
      g.addColorStop(0.00, "rgba(225, 252, 255, 1.0)");
      g.addColorStop(0.15, "rgba(0, 229, 255, 0.85)");
      g.addColorStop(0.35, "rgba(0, 196, 212, 0.45)");
      g.addColorStop(0.60, "rgba(0, 139, 139, 0.15)");
      g.addColorStop(0.85, "rgba(0, 54, 58, 0.03)");
      g.addColorStop(1.00, "rgba(0, 0, 0, 0.0)");
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, 512, 512);
    }
    const tex = new THREE.CanvasTexture(c);
    tex.minFilter = THREE.LinearFilter;
    return tex;
  };

  const createEnergyParticleTexture = () => {
    const c = document.createElement("canvas");
    c.width = c.height = 64;
    const ctx = c.getContext("2d");
    if (ctx) {
      const g = ctx.createRadialGradient(32, 32, 0, 32, 32, 32);
      g.addColorStop(0.0, "rgba(255, 255, 255, 1.0)");
      g.addColorStop(0.20, "rgba(0, 229, 255, 0.95)");
      g.addColorStop(0.50, "rgba(0, 196, 212, 0.35)");
      g.addColorStop(1.0, "rgba(0, 0, 0, 0.0)");
      ctx.fillStyle = g;
      ctx.fillRect(0, 0, 64, 64);
    }
    const tex = new THREE.CanvasTexture(c);
    tex.minFilter = THREE.LinearFilter;
    return tex;
  };

  // ═════════ 1. AMBIENT QUANTUM BACKGROUND (Expanded HUD Mode Only) ═════════
  const bgCount = 1200;
  const bgPos = new Float32Array(bgCount * 3);
  for (let i = 0; i < bgCount; i++) {
    const r = 25 + Math.pow(Math.random(), 0.5) * 55;
    const theta = Math.random() * Math.PI * 2;
    const phi = Math.acos(2 * Math.random() - 1);
    bgPos[i * 3] = r * Math.sin(phi) * Math.cos(theta);
    bgPos[i * 3 + 1] = r * Math.cos(phi);
    bgPos[i * 3 + 2] = r * Math.sin(phi) * Math.sin(theta);
  }
  const bgGeo = new THREE.BufferGeometry();
  bgGeo.setAttribute("position", new THREE.Float32BufferAttribute(bgPos, 3));
  const bgMat = new THREE.PointsMaterial({
    color: CYAN_MID,
    size: 0.05,
    transparent: true,
    opacity: 0.45,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  });
  const bgField = new THREE.Points(bgGeo, bgMat);
  bgField.visible = false; // Hidden in compact mode to ensure pure boundary-less orb
  root.add(bgField);

  // ═════════ 2. VICTOR PERFECT ENERGY ORB ═════════
  const coreGroup = new THREE.Group();
  root.add(coreGroup);

  // A. Inner High-Intensity Radiant Nucleus
  const coreRadius = 0.62;
  const nucleusGeo = new THREE.SphereGeometry(coreRadius * 0.72, 48, 48);
  const nucleusMat = new THREE.MeshBasicMaterial({
    color: CYAN_ICE,
    transparent: true,
    opacity: 0.96,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  });
  const nucleusMesh = new THREE.Mesh(nucleusGeo, nucleusMat);
  coreGroup.add(nucleusMesh);

  // B. Volumetric Pulsating Plasma Core Sphere with Noise Shader
  const plasmaGeo = new THREE.SphereGeometry(coreRadius, 96, 96);
  const plasmaUniforms = {
    uTime: { value: 0 },
    uEnergy: { value: 0 },
    uColorCore: { value: new THREE.Color(CYAN_ICE) },
    uColorHot: { value: new THREE.Color(CYAN_GLOW) },
    uColorDark: { value: new THREE.Color(CYAN_DARK) },
  };

  const plasmaMat = new THREE.ShaderMaterial({
    uniforms: plasmaUniforms,
    transparent: true,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
    vertexShader: `
      varying vec3 vNormal;
      varying vec3 vPosition;
      varying vec3 vViewPosition;
      uniform float uTime;
      uniform float uEnergy;

      // 3D Simplex noise approximation
      vec3 mod289(vec3 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
      vec4 mod289(vec4 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
      vec4 permute(vec4 x) { return mod289(((x*34.0)+1.0)*x); }
      vec4 taylorInvSqrt(vec4 r) { return 1.79284291400159 - 0.85373472095314 * r; }

      float snoise(vec3 v) {
        const vec2 C = vec2(1.0/6.0, 1.0/3.0);
        const vec4 D = vec4(0.0, 0.5, 1.0, 2.0);
        vec3 i  = floor(v + dot(v, C.yyy));
        vec3 x0 = v - i + dot(i, C.xxx);
        vec3 g = step(x0.yzx, x0.xyz);
        vec3 l = 1.0 - g;
        vec3 i1 = min(g.xyz, l.zxy);
        vec3 i2 = max(g.xyz, l.zxy);
        vec3 x1 = x0 - i1 + C.xxx;
        vec3 x2 = x0 - i2 + C.yyy;
        vec3 x3 = x0 - D.yyy;
        i = mod289(i);
        vec4 p = permute(permute(permute(
                  i.z + vec4(0.0, i1.z, i2.z, 1.0))
                + i.y + vec4(0.0, i1.y, i2.y, 1.0))
                + i.x + vec4(0.0, i1.x, i2.x, 1.0));
        float n_ = 0.142857142857;
        vec3 ns = n_ * D.wyz - D.xzx;
        vec4 j = p - 49.0 * floor(p * ns.z * ns.z);
        vec4 x_ = floor(j * ns.z);
        vec4 y_ = floor(j - 7.0 * x_);
        vec4 x = x_ *ns.x + ns.yyyy;
        vec4 y = y_ *ns.x + ns.yyyy;
        vec4 h = 1.0 - abs(x) - abs(y);
        vec4 b0 = vec4(x.xy, y.xy);
        vec4 b1 = vec4(x.zw, y.zw);
        vec4 s0 = floor(b0)*2.0 + 1.0;
        vec4 s1 = floor(b1)*2.0 + 1.0;
        vec4 sh = -step(h, vec4(0.0));
        vec4 a0 = b0.xzyw + s0.xzyw*sh.xxyy;
        vec4 a1 = b1.xzyw + s1.xzyw*sh.zzww;
        vec3 p0 = vec3(a0.xy, h.x);
        vec3 p1 = vec3(a0.zw, h.y);
        vec3 p2 = vec3(a1.xy, h.z);
        vec3 p3 = vec3(a1.zw, h.w);
        vec4 norm = taylorInvSqrt(vec4(dot(p0,p0), dot(p1,p1), dot(p2, p2), dot(p3,p3)));
        p0 *= norm.x; p1 *= norm.y; p2 *= norm.z; p3 *= norm.w;
        vec4 m = max(0.6 - vec4(dot(x0,x0), dot(x1,x1), dot(x2,x2), dot(x3,x3)), 0.0);
        m = m * m;
        return 42.0 * dot(m*m, vec4(dot(p0,x0), dot(p1,x1), dot(p2,x2), dot(p3,x3)));
      }

      void main() {
        vNormal = normalize(normalMatrix * normal);
        vPosition = position;
        float noise1 = snoise(position * 2.4 + vec3(0.0, uTime * 0.9, 0.0));
        float noise2 = snoise(position * 4.6 - vec3(uTime * 1.3, 0.0, uTime * 0.8));
        float displacement = (noise1 * 0.65 + noise2 * 0.35) * (0.04 + uEnergy * 0.18);
        vec3 displaced = position + normal * displacement;
        vec4 mvPosition = modelViewMatrix * vec4(displaced, 1.0);
        vViewPosition = -mvPosition.xyz;
        gl_Position = projectionMatrix * mvPosition;
      }
    `,
    fragmentShader: `
      varying vec3 vNormal;
      varying vec3 vPosition;
      varying vec3 vViewPosition;
      uniform float uTime;
      uniform float uEnergy;
      uniform vec3 uColorCore;
      uniform vec3 uColorHot;
      uniform vec3 uColorDark;

      void main() {
        vec3 normal = normalize(vNormal);
        vec3 viewDir = normalize(vViewPosition);

        float NdotV = dot(normal, viewDir);
        float fresnel = pow(1.0 - max(0.0, NdotV), 2.2);
        float centerHot = pow(max(0.0, NdotV), 1.6);

        float band = sin(vPosition.y * 7.0 + uTime * 2.2 + sin(vPosition.x * 6.0 + uTime)) * 0.5 + 0.5;

        vec3 col = mix(uColorDark, uColorHot, band * 0.65 + fresnel * 0.75);
        col = mix(col, uColorCore, centerHot * 0.70 + uEnergy * 0.45);
        col += uColorHot * (fresnel * 1.5);

        float alpha = smoothstep(0.0, 0.3, NdotV) * 0.92 + fresnel * 0.88;
        gl_FragColor = vec4(col, min(1.0, alpha));
      }
    `,
  });
  const plasmaMesh = new THREE.Mesh(plasmaGeo, plasmaMat);
  coreGroup.add(plasmaMesh);

  // C. Spherical Luminous Fresnel Aura Shell (Smooth Holographic Rim)
  const auraGeo = new THREE.SphereGeometry(coreRadius * 1.14, 64, 64);
  const auraUniforms = {
    uColorHot: { value: new THREE.Color(CYAN_GLOW) },
  };
  const auraMat = new THREE.ShaderMaterial({
    uniforms: auraUniforms,
    transparent: true,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
    side: THREE.BackSide,
    vertexShader: `
      varying vec3 vNormal;
      varying vec3 vViewPosition;
      void main() {
        vNormal = normalize(normalMatrix * normal);
        vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
        vViewPosition = -mvPosition.xyz;
        gl_Position = projectionMatrix * mvPosition;
      }
    `,
    fragmentShader: `
      varying vec3 vNormal;
      varying vec3 vViewPosition;
      uniform vec3 uColorHot;
      void main() {
        float rim = pow(1.0 - abs(dot(normalize(vNormal), normalize(vViewPosition))), 2.6);
        gl_FragColor = vec4(uColorHot, rim * 0.78);
      }
    `,
  });
  const auraMesh = new THREE.Mesh(auraGeo, auraMat);
  coreGroup.add(auraMesh);

  // D. Atmospheric Outer Corona Glow Shell
  const coronaShellGeo = new THREE.SphereGeometry(coreRadius * 1.35, 48, 48);
  const coronaShellMat = new THREE.ShaderMaterial({
    uniforms: auraUniforms,
    transparent: true,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
    side: THREE.BackSide,
    vertexShader: `
      varying vec3 vNormal;
      varying vec3 vViewPosition;
      void main() {
        vNormal = normalize(normalMatrix * normal);
        vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
        vViewPosition = -mvPosition.xyz;
        gl_Position = projectionMatrix * mvPosition;
      }
    `,
    fragmentShader: `
      varying vec3 vNormal;
      varying vec3 vViewPosition;
      uniform vec3 uColorHot;
      void main() {
        float rim = pow(1.0 - abs(dot(normalize(vNormal), normalize(vViewPosition))), 3.8);
        gl_FragColor = vec4(uColorHot, rim * 0.42);
      }
    `,
  });
  const coronaShellMesh = new THREE.Mesh(coronaShellGeo, coronaShellMat);
  coreGroup.add(coronaShellMesh);

  // E. Central Soft Radial Billboard Corona Sprite
  const coronaTex = createCoronaGlowTexture();
  const coronaSpriteMat = new THREE.SpriteMaterial({
    map: coronaTex,
    color: CYAN_HOT,
    transparent: true,
    opacity: 0.88,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  });
  const coronaSprite = new THREE.Sprite(coronaSpriteMat);
  coronaSprite.scale.set(3.8, 3.8, 1.0);
  coreGroup.add(coronaSprite);

  // F. Expanding Spherical Audio Shockwaves (Outward Emitting Energy Waves)
  const shockwaves: THREE.Mesh[] = [];
  const waveCount = 3;
  for (let w = 0; w < waveCount; w++) {
    const swGeo = new THREE.SphereGeometry(1.0, 36, 36);
    const swMat = new THREE.ShaderMaterial({
      uniforms: {
        uColor: { value: new THREE.Color(CYAN_GLOW) },
        uAlpha: { value: 0.0 },
      },
      transparent: true,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
      side: THREE.BackSide,
      vertexShader: `
        varying vec3 vNormal;
        varying vec3 vViewPosition;
        void main() {
          vNormal = normalize(normalMatrix * normal);
          vec4 mvPosition = modelViewMatrix * vec4(position, 1.0);
          vViewPosition = -mvPosition.xyz;
          gl_Position = projectionMatrix * mvPosition;
        }
      `,
      fragmentShader: `
        varying vec3 vNormal;
        varying vec3 vViewPosition;
        uniform vec3 uColor;
        uniform float uAlpha;
        void main() {
          float rim = pow(1.0 - abs(dot(normalize(vNormal), normalize(vViewPosition))), 2.4);
          gl_FragColor = vec4(uColor, rim * uAlpha);
        }
      `,
    });
    const sw = new THREE.Mesh(swGeo, swMat);
    coreGroup.add(sw);
    shockwaves.push(sw);
  }

  // ═════════ 3. ISOTROPIC 3D SPHERICAL QUANTUM HALO (2,600 Particles) ═════════
  // Pure 3D spherical constellation surrounding the orb — zero flat accretion discs or solar system rings
  const particleCount = 2600;
  const particlePos = new Float32Array(particleCount * 3);
  const particleRadii = new Float32Array(particleCount);
  const particlePhis = new Float32Array(particleCount);
  const particleThetas = new Float32Array(particleCount);
  const particleSpeeds = new Float32Array(particleCount);

  for (let i = 0; i < particleCount; i++) {
    const r = coreRadius * 1.15 + Math.pow(Math.random(), 0.6) * 1.65; // Isotropic spherical shell
    const phi = Math.acos(2 * Math.random() - 1);                      // Uniform spherical elevation
    const theta = Math.random() * Math.PI * 2;                         // Uniform azimuth
    particleRadii[i] = r;
    particlePhis[i] = phi;
    particleThetas[i] = theta;
    particleSpeeds[i] = (0.25 + Math.random() * 0.45) * (Math.random() > 0.5 ? 1 : -1);

    particlePos[i * 3] = r * Math.sin(phi) * Math.cos(theta);
    particlePos[i * 3 + 1] = r * Math.cos(phi);
    particlePos[i * 3 + 2] = r * Math.sin(phi) * Math.sin(theta);
  }

  const particleTex = createEnergyParticleTexture();
  const particleGeo = new THREE.BufferGeometry();
  particleGeo.setAttribute("position", new THREE.Float32BufferAttribute(particlePos, 3));
  const particleMat = new THREE.PointsMaterial({
    map: particleTex,
    color: CYAN_HOT,
    size: 0.075,
    transparent: true,
    opacity: 0.88,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  });
  const quantumHalo = new THREE.Points(particleGeo, particleMat);
  coreGroup.add(quantumHalo);

  // ═════════ STATE & CAMERA MANAGEMENT ═════════
  let expanded = false;
  let presentationInitialized = false;
  let disposed = false;
  let contextLost = false;
  let raf = 0;
  let frames = 0;
  let lastRender = 0;
  let status: OrbStatus = "idle";
  let speed = 1.0;
  let pulseHz = 1.5;
  let audioLevel = 0;
  let energy = 0;

  const home = () => new THREE.Vector3(0, expanded ? 1.8 : 0.0, expanded ? 5.8 : 4.4);
  const spherical = new THREE.Spherical();
  const offset = new THREE.Vector3();

  const rotateBy = (theta: number, phi: number) => {
    offset.copy(camera.position).sub(controls.target);
    spherical.setFromVector3(offset);
    spherical.theta -= theta;
    spherical.phi = THREE.MathUtils.clamp(spherical.phi - phi, 0.08, Math.PI - 0.08);
    spherical.makeSafe();
    offset.setFromSpherical(spherical);
    camera.position.copy(controls.target).add(offset);
    camera.lookAt(controls.target);
    controls.update();
  };

  const zoomBy = (factor: number) => {
    if (!Number.isFinite(factor) || factor <= 0) return;
    offset.copy(camera.position).sub(controls.target);
    offset.setLength(THREE.MathUtils.clamp(offset.length() * factor, controls.minDistance, controls.maxDistance));
    camera.position.copy(controls.target).add(offset);
    controls.update();
  };

  const resetView = () => {
    camera.position.copy(home());
    controls.target.set(0, 0, 0);
    camera.lookAt(controls.target);
    controls.update();
  };

  const onResize = () => {
    const width = Math.max(1, container.clientWidth);
    const height = Math.max(1, container.clientHeight);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(width, height);
  };

  const setPresentation = (next: boolean) => {
    const changed = !presentationInitialized || expanded !== next;
    if (!changed) return;
    presentationInitialized = true;
    expanded = next;
    controls.enabled = expanded;
    controls.enableRotate = expanded;
    controls.enableZoom = false;
    controls.minDistance = expanded ? 2.8 : 2.0;
    bgField.visible = expanded; // Visible in expanded HUD mode, hidden in compact mode
    if (changed) resetView();
    onResize();
  };

  const statusColors: Record<OrbStatus, number> = {
    idle: CYAN_HOT,
    listening: EMERALD_CYAN,
    processing: VIOLET_CYAN,
    speaking: CYAN_ICE,
    offline: 0x00363a,
  };

  const setStatus = (next: OrbStatus) => {
    if (!(next in statusColors)) next = "idle";
    status = next;
    const colorHex = statusColors[next];
    const threeColor = new THREE.Color(colorHex);

    nucleusMat.color.setHex(next === "offline" ? 0x00363a : next === "speaking" ? CYAN_ICE : colorHex);
    plasmaUniforms.uColorHot.value.set(threeColor);
    plasmaUniforms.uColorCore.value.setHex(next === "speaking" ? 0xffffff : CYAN_ICE);
    auraUniforms.uColorHot.value.set(threeColor);
    coronaSpriteMat.color.set(threeColor);
    particleMat.color.set(threeColor);
    shockwaves.forEach(sw => {
      ((sw.material as THREE.ShaderMaterial).uniforms.uColor.value as THREE.Color).set(threeColor);
    });
  };

  const setAudioLevel = (level: number) => {
    audioLevel = Number.isFinite(level) ? THREE.MathUtils.clamp(level, 0, 1) : 0;
  };

  const setDynamics = (nextSpeed: number, pulse: number, _active = false) => {
    speed = Number.isFinite(nextSpeed) ? THREE.MathUtils.clamp(nextSpeed, 0.2, 2.5) : 1.0;
    pulseHz = Number.isFinite(pulse) ? THREE.MathUtils.clamp(pulse, 0.5, 3.5) : 1.5;
  };

  const getCameraDistance = () => camera.position.distanceTo(controls.target);
  const getCameraPosition = () => ({
    x: +camera.position.x.toFixed(4),
    y: +camera.position.y.toFixed(4),
    z: +camera.position.z.toFixed(4),
  });
  const getDiagnostics = () => ({
    expanded,
    satellites: particleCount + (expanded ? bgCount : 0),
    draws: renderer.info.render.calls,
    frames,
    contextLost,
  });

  // ═════════ USER INTERACTION HANDLERS ═════════
  const onWheel = (event: WheelEvent) => {
    if (!Number.isFinite(event.deltaY) || event.deltaY === 0) return;
    event.preventDefault();
    zoomBy(Math.exp(THREE.MathUtils.clamp(event.deltaY, -240, 240) * 0.001));
  };

  const pointers = new Map<number, PointerEvent>();
  let pinchDistance = 0;
  const onPointerDown = (event: PointerEvent) => {
    pointers.set(event.pointerId, event);
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      pinchDistance = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
    }
  };
  const onPointerMove = (event: PointerEvent) => {
    if (!pointers.has(event.pointerId)) return;
    pointers.set(event.pointerId, event);
    if (pointers.size !== 2) return;
    const [a, b] = [...pointers.values()];
    const distance = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
    if (pinchDistance > 8 && distance > 8) zoomBy(THREE.MathUtils.clamp(pinchDistance / distance, 0.88, 1.14));
    pinchDistance = distance;
    event.preventDefault();
  };
  const onPointerEnd = (event: PointerEvent) => {
    pointers.delete(event.pointerId);
    if (pointers.size < 2) pinchDistance = 0;
  };

  const onLost = (event: Event) => {
    event.preventDefault();
    contextLost = true;
    document.body.dataset.orbContext = "lost";
  };
  const onRestored = () => {
    contextLost = false;
    document.body.dataset.orbContext = "ready";
    onResize();
  };

  renderer.domElement.addEventListener("webglcontextlost", onLost);
  renderer.domElement.addEventListener("webglcontextrestored", onRestored);
  container.addEventListener("wheel", onWheel, { passive: false });
  renderer.domElement.addEventListener("pointerdown", onPointerDown);
  renderer.domElement.addEventListener("pointermove", onPointerMove, { passive: false });
  renderer.domElement.addEventListener("pointerup", onPointerEnd);
  renderer.domElement.addEventListener("pointercancel", onPointerEnd);
  window.addEventListener("resize", onResize);
  const resizeObserver = new ResizeObserver(onResize);
  resizeObserver.observe(container);

  setPresentation(document.body.classList.contains("expanded"));
  document.body.dataset.orbContext = "ready";
  resetView();
  onResize();

  // ═════════ ANIMATION & ENERGY DYNAMICS ═════════
  const clock = new THREE.Clock();
  const waveProg = [0.0, 0.33, 0.66];

  const animate = () => {
    if (disposed) return;
    raf = requestAnimationFrame(animate);
    if (document.hidden || contextLost) return;
    const timestamp = performance.now();
    if (timestamp - lastRender < 1000 / 60 - 1) return;
    const dt = Math.min((timestamp - lastRender) / 1000, 0.08);
    lastRender = timestamp;
    const time = clock.getElapsedTime();

    // Responsive energy tracking
    const targetEnergy = Math.max(audioLevel, status === "speaking" ? 0.55 : status === "listening" ? 0.30 : 0.08);
    energy = THREE.MathUtils.lerp(energy, targetEnergy, 1 - Math.exp(-dt * 9.5));
    const activityMult = (status === "speaking" ? 1.6 : status === "processing" ? 1.8 : 1.0) * speed;

    // 1. Core Sphere Pulsing & Harmonic Breathing
    const pulseFactor = 1.0 + Math.sin(time * pulseHz * Math.PI * 2) * (0.04 + energy * 0.28);
    nucleusMesh.scale.setScalar(pulseFactor * (1.0 + energy * 0.15));
    plasmaMesh.scale.setScalar(pulseFactor);
    auraMesh.scale.setScalar(pulseFactor * 1.02);
    coronaShellMesh.scale.setScalar(pulseFactor * 1.05);

    plasmaUniforms.uTime.value = time * activityMult;
    plasmaUniforms.uEnergy.value = energy;

    // Subtle gentle 3D rotation of the core group
    coreGroup.rotation.y += dt * 0.22 * activityMult;
    coreGroup.rotation.x = Math.sin(time * 0.35) * 0.08;

    // 2. Volumetric Corona Halo Expansion
    coronaSprite.scale.setScalar(3.6 * pulseFactor * (1.0 + energy * 0.52));
    coronaSpriteMat.opacity = Math.min(1.0, 0.72 + energy * 0.40);

    // 3. Expanding Spherical Audio Shockwaves
    shockwaves.forEach((sw, wIdx) => {
      waveProg[wIdx] += dt * (0.45 + energy * 0.90);
      if (waveProg[wIdx] > 1.0) waveProg[wIdx] = 0.0;
      const prog = waveProg[wIdx];
      const maxR = coreRadius * 3.4;
      const curR = coreRadius * 1.05 + prog * (maxR - coreRadius * 1.05);
      sw.scale.setScalar(curR);
      const alpha = Math.sin(prog * Math.PI) * (status === "listening" || status === "speaking" ? 0.40 + energy * 0.45 : 0.08);
      const swShaderMat = sw.material as THREE.ShaderMaterial;
      swShaderMat.uniforms.uAlpha.value = alpha;
    });

    // 4. Isotropic 3D Spherical Quantum Halo Vortex
    const positions = quantumHalo.geometry.attributes.position.array as Float32Array;
    for (let i = 0; i < particleCount; i++) {
      particleThetas[i] += dt * (particleSpeeds[i] * 0.32) * activityMult;
      const th = particleThetas[i];
      const ph = particlePhis[i] + Math.sin(time * 0.5 + th) * 0.04;
      const baseR = particleRadii[i];
      // Wave breathing expansion on audio energy
      const r = baseR * (1.0 + energy * 0.22 * Math.sin(th * 2.0 + time * 2.5));

      positions[i * 3] = r * Math.sin(ph) * Math.cos(th);
      positions[i * 3 + 1] = r * Math.cos(ph);
      positions[i * 3 + 2] = r * Math.sin(ph) * Math.sin(th);
    }
    quantumHalo.geometry.attributes.position.needsUpdate = true;

    // 5. Ambient Background Drift (when visible)
    if (bgField.visible) {
      bgField.rotation.y += dt * 0.008;
    }

    controls.update();
    renderer.render(scene, camera);
    frames++;
  };
  raf = requestAnimationFrame(animate);

  return {
    rotateBy,
    zoomBy,
    zoomIn: () => zoomBy(0.82),
    zoomOut: () => zoomBy(1.22),
    resetView,
    setStatus,
    setDynamics,
    setPresentation,
    setAudioLevel,
    getCameraDistance,
    getCameraPosition,
    getDiagnostics,
    dispose: () => {
      disposed = true;
      cancelAnimationFrame(raf);
      resizeObserver.disconnect();
      window.removeEventListener("resize", onResize);
      renderer.domElement.removeEventListener("webglcontextlost", onLost);
      renderer.domElement.removeEventListener("webglcontextrestored", onRestored);
      container.removeEventListener("wheel", onWheel);
      renderer.domElement.removeEventListener("pointerdown", onPointerDown);
      renderer.domElement.removeEventListener("pointermove", onPointerMove);
      renderer.domElement.removeEventListener("pointerup", onPointerEnd);
      renderer.domElement.removeEventListener("pointercancel", onPointerEnd);
      controls.dispose();

      scene.traverse(object => {
        const mesh = object as THREE.Mesh;
        mesh.geometry?.dispose();
        const materials = Array.isArray(mesh.material) ? mesh.material : mesh.material ? [mesh.material] : [];
        materials.forEach(material => {
          const anyMat = material as THREE.Material & { map?: THREE.Texture };
          anyMat.map?.dispose();
          material.dispose();
        });
      });

      coronaTex.dispose();
      particleTex.dispose();
      renderer.dispose();
      renderer.domElement.remove();
    },
  };
}

declare global {
  interface Window {
    initOrb?: (containerId: string) => void;
    victorOrb?: OrbSceneApi;
  }
}

window.initOrb = (containerId: string) => {
  const container = document.getElementById(containerId);
  if (!container) throw new Error(`Orb container '${containerId}' was not found.`);
  window.victorOrb?.dispose();
  window.victorOrb = createOrbScene(container);
};
