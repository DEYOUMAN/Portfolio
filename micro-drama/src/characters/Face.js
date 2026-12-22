import * as THREE from 'three';
import { paramSurface, mesh } from '../engine/geometry.js';
import { soft } from '../engine/materials.js';
import { clamp, lerp, noise, smooth } from '../engine/math.js';

export const NEUTRAL_FACE = {
  browInner: 0, browMid: 0, browOuter: 0, browKnit: 0, // -1..1, positive = up / together
  lid: 1, lidLow: 0, lidSad: 0, // lid: 0 closed, 1 relaxed, 1.5 wide. lidLow: 0..1 squint
  gazeX: 0, gazeY: 0, // radians, + = her left / up
  mouthOpen: 0, mouthSmile: 0.15, mouthWidth: 0, lipTremble: 0, lipPush: 0,
  wet: 0, // tear film 0..1
  tears: [], // [{ side: -1 | 1, p: 0..1 }]
};

/**
 * Head and facial rig. The skull is an analytic star-shaped surface, so brows,
 * lips and tears are re-projected onto it every frame and never float or clip.
 * `shape` lets each character vary the same design language.
 */
export class Face {
  constructor(cfg = {}) {
    this.c = {
      skin: 0x8a5230, lip: 0x7d2f2c, brow: 0x1c0f0a, iris: '#5a2f14', lidColor: 0x6e3b22, lashes: true,
      shape: { w: 0.178, h: 0.205, d: 0.18, jaw: 0.1, cheeks: 0.07, chin: 0.035, nose: 1 },
      eye: { x: 0.069, y: 0.004, r: 0.049 }, browY: 0.076, mouthY: -0.108, mouthW: 0.05, ...cfg,
    };
    this.group = new THREE.Group();
    this.skinMat = soft(this.c.skin, { rough: 0.56, rim: 0.5, side: THREE.DoubleSide });
    this.#skull(); this.#eyes(); this.#brows(); this.#mouth(); this.#tears();
    this.set(NEUTRAL_FACE, 0);
  }

  /** Skull radius along a unit direction. */
  radius(x, y, z) {
    const s = this.c.shape, k = 1 - s.jaw * smooth(-y * 1.15);
    let r = 1 / Math.sqrt((x / (s.w * k)) ** 2 + (y / s.h) ** 2 + (z / s.d) ** 2);
    const b = (cx, cy, cz, amp, sig) => { const l = Math.hypot(cx, cy, cz); r *= 1 + amp * Math.exp(-((x - cx / l) ** 2 + (y - cy / l) ** 2 + (z - cz / l) ** 2) / (sig * sig)); };
    b(0.55, -0.3, 0.78, s.cheeks, 0.36); b(-0.55, -0.3, 0.78, s.cheeks, 0.36);
    b(0, -0.82, 0.58, s.chin, 0.26);
    b(0.4, 0.03, 0.92, -0.05, 0.2); b(-0.4, 0.03, 0.92, -0.05, 0.2);
    b(0, -0.02, 1, 0.045 * s.nose, 0.12); b(0, -0.24, 0.97, 0.15 * s.nose, 0.105);
    b(0.12, -0.285, 0.95, 0.075 * s.nose, 0.07); b(-0.12, -0.285, 0.95, 0.075 * s.nose, 0.07);
    b(0, -0.52, 0.85, 0.035, 0.22);
    return r;
  }
  /** Front surface depth at head-space (x, y). */
  z(x, y) {
    let a = 0, b = 0.32;
    for (let i = 0; i < 20; i++) { const m = (a + b) / 2, l = Math.hypot(x, y, m); if (l < this.radius(x / l, y / l, m / l)) a = m; else b = m; }
    return a;
  }

  #skull() {
    const g = paramSurface(180, 140, (u, v, o) => {
      const a = u * Math.PI * 2 + Math.PI, e = v * Math.PI;
      o.set(Math.sin(a) * Math.sin(e), -Math.cos(e), Math.cos(a) * Math.sin(e));
      o.multiplyScalar(this.radius(o.x, o.y, o.z));
    }, { closeU: true });
    this.skull = mesh(g, this.skinMat, 0, 0, 0, this.group);
    for (const s of [-1, 1]) {
      const ear = mesh(new THREE.SphereGeometry(0.036, 24, 18), this.skinMat, s * (this.c.shape.w + 0.002), -0.012, -0.012, this.group);
      ear.scale.set(0.42, 1.15, 0.8); ear.rotation.set(0.1, s * -0.35, s * -0.12);
    }
  }

  #eyes() {
    const { x, y, r } = this.c.eye, c = this.c;
    const white = new THREE.MeshStandardMaterial({ color: 0xd8cec2, roughness: 0.22 });
    const irisTex = (() => { // v runs from the pole outwards
      const cv = document.createElement('canvas'); cv.width = 256; cv.height = 64; const g = cv.getContext('2d');
      const gr = g.createLinearGradient(0, 0, 0, 64); gr.addColorStop(0, '#1b0b04'); gr.addColorStop(0.45, c.iris); gr.addColorStop(0.82, '#8d5428'); gr.addColorStop(0.9, '#2a1208'); gr.addColorStop(1, '#170903');
      g.fillStyle = gr; g.fillRect(0, 0, 256, 64);
      for (let i = 0; i < 90; i++) { g.fillStyle = i % 2 ? 'rgba(210,140,70,.22)' : 'rgba(30,10,0,.25)'; g.fillRect((i * 97) % 256, 26, 1.6, 26); }
      const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace; return t;
    })();
    const irisMat = new THREE.MeshStandardMaterial({ map: irisTex, roughness: 0.12 });
    const pupilMat = new THREE.MeshStandardMaterial({ color: 0x050303, roughness: 0.1 });
    this.lidMat = soft(c.lidColor, { rough: 0.5, rim: 0.3, side: THREE.DoubleSide });
    const lash = new THREE.MeshStandardMaterial({ color: 0x0c0605, roughness: 0.8 });
    const spark = new THREE.MeshBasicMaterial({ color: new THREE.Color(2.2, 2.0, 1.8) });
    this.filmMat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.03, transparent: true, opacity: 0, emissive: 0x8fa5c0, emissiveIntensity: 0.25, depthWrite: false });
    this.eyes = [-1, 1].map((side) => {
      const g = new THREE.Group(); g.position.set(side * x, y, this.z(side * x, y) - r * 0.6); g.rotation.y = side * 0.16; this.group.add(g);
      const ball = new THREE.Group(); g.add(ball);
      const cap = (R, th, m) => { const k = mesh(new THREE.SphereGeometry(R, 40, 16, 0, Math.PI * 2, 0, th), m, 0, 0, 0, ball); k.rotation.x = Math.PI / 2; k.castShadow = false; return k; };
      mesh(new THREE.SphereGeometry(r, 40, 30), white, 0, 0, 0, ball).castShadow = false;
      cap(r * 1.006, 0.58, irisMat); cap(r * 1.011, 0.29, pupilMat);
      // cartoon catch-lights stay with the light, not with the gaze
      const dot = (ax, ay, s) => { const m = mesh(new THREE.SphereGeometry(r * s, 14, 10), spark, 0, 0, 0, g, false); m.userData.a = [ax, ay]; return m; };
      const sparks = [dot(-0.24, 0.24, 0.12), dot(0.2, -0.2, 0.06), dot(-0.02, -0.36, 0.05)];
      const lids = new THREE.Group(); g.add(lids);
      const R = r * 1.055;
      const up = mesh(new THREE.SphereGeometry(R, 40, 18, 0, Math.PI * 2, 0, Math.PI / 2), this.lidMat, 0, 0, 0, lids);
      const low = mesh(new THREE.SphereGeometry(R, 40, 18, 0, Math.PI * 2, Math.PI / 2, Math.PI / 2), this.lidMat, 0, 0, 0, lids);
      if (c.lashes) {
        const lg = new THREE.TorusGeometry(R * 1.01, r * 0.085, 8, 40, Math.PI); lg.rotateX(Math.PI / 2); mesh(lg, lash, 0, 0, 0, up);
        for (let i = 0; i < 3; i++) { // outer flick
          const a = 0.62 + i * 0.2, f = mesh(new THREE.ConeGeometry(r * 0.075, r * (0.42 - i * 0.06), 6), lash, 0, 0, 0, up);
          const d = new THREE.Vector3(side * Math.cos(a), 0, Math.sin(a)); f.position.copy(d).multiplyScalar(R * 1.1); f.position.y += r * 0.1;
          f.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.clone().add(new THREE.Vector3(side * 0.3, 0.9, 0)).normalize());
        }
      }
      const fg = new THREE.TorusGeometry(R * 0.985, r * 0.05, 10, 40, Math.PI * 0.8); fg.rotateZ(Math.PI * 0.1); fg.rotateX(Math.PI / 2);
      const film = mesh(fg, this.filmMat, 0, 0, 0, low, false);
      return { side, g, ball, lids, up, low, film, sparks };
    });
  }

  #brows() {
    const m = soft(this.c.brow, { rough: 0.85, rim: 0.15, side: THREE.DoubleSide });
    this.brows = [-1, 1].map((side) => {
      const g = paramSurface(28, 6, (s, v, o) => {
        const f = this.f || NEUTRAL_FACE;
        const x = lerp(0.03 - 0.013 * f.browKnit, 0.122, s);
        const y = this.c.browY + 0.017 * Math.sin(Math.PI * Math.min(1, s * 0.85 + 0.05)) - 0.012 * s * s
          + 0.03 * f.browInner * (1 - s) ** 1.6 + 0.022 * f.browMid * Math.sin(Math.PI * s) + 0.024 * f.browOuter * s ** 1.4;
        const th = 0.0095 * Math.min(1, (s + 0.12) * 5) * (1 - s * 0.72) * (s >= 1 ? 0.2 : 1), a = v * Math.PI;
        const yy = y - Math.cos(a) * th;
        o.set(side * x, yy, this.z(x, yy) - 0.002 + Math.sin(a) * 0.0085);
      });
      return mesh(g, m, 0, 0, 0, this.group);
    });
  }

  #mouth() {
    const c = this.c;
    const lipM = soft(c.lip, { rough: 0.34, rim: 0.2, side: THREE.DoubleSide });
    const inner = new THREE.MeshStandardMaterial({ color: 0x2a0707, roughness: 0.6, side: THREE.DoubleSide });
    const teeth = new THREE.MeshStandardMaterial({ color: 0xc9beb0, roughness: 0.35, side: THREE.DoubleSide });
    const shape = (u) => { // u -1..1
      const f = this.f || NEUTRAL_FACE, n = this.lipNoise || [0, 0];
      const e = Math.max(0, 1 - u * u), W = c.mouthW * (1 + 0.35 * f.mouthWidth - 0.12 * f.mouthOpen);
      const mid = c.mouthY + 0.024 * f.mouthSmile * (u * u - 0.35) + n[0] * 0.0022 * Math.cos(u * 3);
      const o = 0.034 * f.mouthOpen;
      const iu = mid + o * 0.45 * e ** 0.75 + 0.0022 * Math.cos(u * 9) * e, il = Math.min(iu, mid - o * 0.55 * e ** 0.75 + 0.0022 * Math.cos(u * 9) * e + f.lipPush * 0.005 * e + n[1] * 0.0028 * e);
      const ou = iu + 0.0155 * e ** 0.62 * (1 - 0.22 * Math.exp(-((u / 0.16) ** 2))), ol = il - 0.0195 * e ** 0.55;
      return { x: u * W, iu, il, ou, ol, e };
    };
    const lip = (a, b, bulge) => paramSurface(40, 8, (p, v, o) => {
      const q = shape(p * 2 - 1), y = lerp(q[a], q[b], v);
      o.set(q.x, y, this.z(Math.abs(q.x), y) - 0.0015 + Math.sin(Math.PI * clamp(v * 0.92 + 0.04)) ** 0.7 * bulge * q.e ** 0.45);
    });
    const flat = (fn, dz) => paramSurface(30, 4, (p, v, o) => {
      const q = shape((p * 2 - 1) * 0.97), [y0, y1] = fn(q), y = lerp(y0, y1, v); o.set(q.x, y, this.z(Math.abs(q.x), y) + dz);
    });
    this.lips = [
      mesh(lip('iu', 'ou', 0.0105), lipM, 0, 0, 0, this.group), mesh(lip('ol', 'il', 0.0135), lipM, 0, 0, 0, this.group),
      mesh(flat((q) => [q.il, q.iu], 0.001), inner, 0, 0, 0, this.group), mesh(flat((q) => [Math.max(q.il, q.iu - Math.min(0.0095, (q.iu - q.il) * 0.42)), q.iu], 0.0022), teeth, 0, 0, 0, this.group),
    ];
  }

  tearPath(side, p) { // under the eye -> cheek -> jaw
    const k = clamp(p), x = 0.078 + 0.03 * Math.sin(k * 2.1) - 0.02 * k * k + 0.002 * Math.sin(k * 14), y = -0.036 - 0.128 * k;
    return [side * x, y, this.z(x, y)];
  }
  #tears() {
    this.tearMat = new THREE.MeshStandardMaterial({ color: 0xdfeeff, roughness: 0.04, transparent: true, opacity: 0.5, emissive: 0x7f98b8, emissiveIntensity: 0.1 });
    this.trailMat = new THREE.MeshStandardMaterial({ color: 0xdfe9f5, roughness: 0.06, transparent: true, opacity: 0.3, side: THREE.DoubleSide, depthWrite: false });
    this.tearSlots = [0, 1, 2, 3].map(() => {
      const s = { side: 1, p: 0 };
      const g = new THREE.SphereGeometry(0.0085, 20, 16), a = g.attributes.position; // teardrop
      for (let i = 0; i < a.count; i++) { const y = a.getY(i); if (y > 0) { const k = 1 - y / 0.0085 * 0.55; a.setX(i, a.getX(i) * k); a.setZ(i, a.getZ(i) * k); a.setY(i, y * 1.7); } }
      g.computeVertexNormals();
      s.drop = mesh(g, this.tearMat, 0, 0, 0, this.group, false);
      s.trail = mesh(paramSurface(4, 26, (u, v, o) => {
        const [x, y, z] = this.tearPath(s.side, v * s.p), a = (u - 0.5) * 2; o.set(x + a * 0.0036, y, z + 0.0006 + (1 - a * a) * 0.0018);
      }), this.trailMat, 0, 0, 0, this.group, false);
      return s;
    });
  }

  /** Apply an expression. Missing keys fall back to neutral. */
  set(face, t) {
    const f = this.f = { ...NEUTRAL_FACE, ...face };
    this.lipNoise = [noise(t * 9, 3) * f.lipTremble, noise(t * 13, 5) * f.lipTremble];
    for (const e of this.eyes) {
      const wide = Math.max(0, f.lid - 1);
      e.g.scale.setScalar(1 + wide * 0.1);
      e.ball.rotation.set(-f.gazeY, f.gazeX - e.side * 0.1, 0);
      e.up.rotation.x = lerp(0.3, -0.42, Math.min(1, f.lid)) - wide * 0.75;
      e.low.rotation.x = lerp(0.6, 0.22, f.lidLow) + wide * 0.22;
      e.lids.rotation.z = -e.side * 0.42 * f.lidSad;
      e.film.scale.set(1, 0.6 + f.wet * 1.2, 1);
      const R = this.c.eye.r * 1.0;
      e.sparks.forEach((m, i) => {
        const [ax, ay] = m.userData.a, w = i === 0 ? 1 : i === 1 ? 0.6 + 0.6 * f.wet : f.wet;
        const jx = f.wet * 0.03 * noise(t * 5 + i * 9, i), x = ax + f.gazeX * 0.55 + jx, y = ay + f.gazeY * 0.55;
        m.position.set(Math.sin(x) * Math.cos(y), Math.sin(y), Math.cos(x) * Math.cos(y)).multiplyScalar(R);
        m.scale.setScalar(Math.max(0.001, w * (f.lid < 0.35 ? 0.001 : 1)) ); m.scale.z *= 0.5;
      });
    }
    this.filmMat.opacity = 0.2 * f.wet;
    for (const m of [...this.brows, ...this.lips]) m.geometry.rebuild();
    this.tearSlots.forEach((s, i) => {
      const d = f.tears[i], on = !!d && d.p > 0; s.trail.visible = on; s.drop.visible = on && d.p < 1;
      if (!on) return;
      s.side = d.side; s.p = d.p; s.trail.geometry.rebuild();
      const [x, y, z] = this.tearPath(d.side, d.p); s.drop.position.set(x, y, z + 0.002);
      s.drop.scale.setScalar(smooth(d.p * 10) * (d.p > 0.9 ? (1 - d.p) * 10 : 1) + 0.001);
    });
  }
}
