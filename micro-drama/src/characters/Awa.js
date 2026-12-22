import * as THREE from 'three';
import { Character } from './Character.js';
import { paramSurface, tube, mesh, ball } from '../engine/geometry.js';
import { soft, gold } from '../engine/materials.js';
import { waxPrint } from '../engine/textures.js';
import { lerp, smooth, noise } from '../engine/math.js';

/** Design sheet. Change values here and every episode follows. */
export const AWA = {
  skin: 0x8a5638, nail: 0xb3261e, shoe: 0xa8472a,
  dress: 0xf3b21b,
  wax: { ground: '#1c2f73', a: '#ee6a1c', b: '#ffcf4f', c: '#fff1d6' },
  face: { lip: 0x8e3330, lidColor: 0x74402a, iris: '#5b3015' },
};

/** Awa: late 20s, Abidjan. Wax-print headwrap, yellow dress, gold hoops. */
export class Awa extends Character {
  constructor() { super(AWA); }

  dress() {
    this.waxMat = soft(0xffffff, { map: waxPrint(AWA.wax, [6, 2]), rough: 0.72, rim: 0.4, side: THREE.DoubleSide });
    this.waxFlat = soft(0xffffff, { map: waxPrint(AWA.wax, [1, 1]), rough: 0.72, rim: 0.4, side: THREE.DoubleSide });
    this.waxSmall = soft(0xffffff, { map: waxPrint(AWA.wax, [0.6, 9]), rough: 0.72, rim: 0.4, side: THREE.DoubleSide });
    this.waxBelt = soft(0xffffff, { map: waxPrint(AWA.wax, [8, 0.6]), rough: 0.72, rim: 0.4, side: THREE.DoubleSide });
    this.cloth = soft(AWA.dress, { rough: 0.66, rim: 0.45, side: THREE.DoubleSide });
    this.buildHeadwrap(); this.buildDress(); this.buildJewels();
  }

  buildHeadwrap() {
    const rig = this.rig, H = this.wrap = new THREE.Group(); this.head.add(H);
    // hem elevation: high over the forehead, just above the ears, low at the nape
    const hem = (a) => { const f = (Math.cos(a) + 1) / 2; return lerp(-0.42, 0.84, smooth(f) ** 0.85); };
    const surf = (u, v, o, lift = 0) => {
      const a = u * Math.PI * 2 + Math.PI, e = lerp(hem(a), Math.PI / 2, v);
      o.set(Math.sin(a) * Math.cos(e), Math.sin(e), Math.cos(a) * Math.cos(e));
      const body = Math.sin(Math.PI * Math.min(1, v * 1.15 + 0.06)) ** 0.8;
      const back = 0.5 - 0.5 * Math.cos(a);
      const w = v * 7.5 + 1.1 * Math.cos(a) + 0.5 * Math.sin(2 * a), saw = w - Math.floor(w); // overlapping folds
      const fold = 0.011 * Math.sin(Math.PI * saw ** 0.6) * smooth(v * 6) * (1 - smooth((v - 0.8) * 5));
      return o.multiplyScalar(rig.radius(o.x, o.y, o.z) * 1.025 + 0.006 + body * (0.026 + 0.045 * back) + fold + lift);
    };
    mesh(paramSurface(200, 90, (u, v, o) => surf(u, v, o), { closeU: true }), this.waxMat, 0, 0, 0, H);
    const ring = []; for (let i = 0; i <= 90; i++) ring.push(surf(i / 90, 0.012, new THREE.Vector3(), 0.004));
    mesh(tube(ring, () => 0.0135, 12), this.waxSmall, 0, 0, 0, H);
    // front knot with a pleated, gele-style fan
    const knot = new THREE.Group(); knot.position.set(0.012, 0.205, 0.085); knot.rotation.set(-0.12, 0, -0.1); H.add(knot);
    const fan = (span, len, pleats, curl, z, tilt) => {
      const g = new THREE.Group(); g.position.z = z; g.rotation.z = tilt; knot.add(g);
      const geo = paramSurface(120, 24, (u, v, o) => {
        const a = (u - 0.5) * 2, f = a * span, k = 0.12 + 0.88 * v, L = len * (1 - 0.16 * a * a + 0.03 * Math.cos(a * pleats * Math.PI));
        return o.set(Math.sin(f) * L * k, Math.cos(f) * L * k, 0.016 * k * Math.cos(a * pleats * Math.PI) - curl * k * k + 0.02 * Math.sin(Math.PI * k));
      });
      const uv = geo.attributes.uv, p = geo.attributes.position; // flat, unstretched print
      for (let i = 0; i < uv.count; i++) uv.setXY(i, p.getX(i) * 6.5 + 0.5, p.getY(i) * 6.5);
      mesh(geo, this.waxFlat, 0, 0, 0, g).castShadow = false; return g; // would stripe her forehead
    };
    fan(1.12, 0.215, 7, 0.075, -0.022, 0.1);
    this.tail = fan(0.8, 0.15, 5, 0.02, 0.012, -0.28);
    ball(0.042, this.waxFlat, 0, 0.012, 0.018, knot, 1.25, 0.9, 0.8).castShadow = false;
  }

  buildDress() {
    // bodice, in torso space
    const prof = [[-0.03, 0.118], [0.02, 0.114], [0.08, 0.12], [0.15, 0.139], [0.21, 0.148], [0.27, 0.147], [0.32, 0.146], [0.35, 0.13], [0.372, 0.104], [0.383, 0.085]];
    const curve = new THREE.CatmullRomCurve3(prof.map(([y, r]) => new THREE.Vector3(r, y, 0)));
    const body = (grow) => (u, v, o) => {
      const p = curve.getPoint(v), a = u * Math.PI * 2, s = Math.sin(a), c = Math.cos(a);
      let z = c * (p.x + grow) * 0.76; const x = s * (p.x + grow) * (1 + 0.12 * smooth((p.y - 0.22) * 8));
      if (c > 0) for (const q of [-1, 1]) z += 0.026 * Math.exp(-(((x - q * 0.06) / 0.05) ** 2) - (((p.y - 0.2) / 0.055) ** 2));
      return o.set(x, p.y - (c > 0 ? 0.03 * smooth((v - 0.8) * 5) * c : 0), z);
    };
    mesh(paramSurface(64, 40, body(0.004), { closeU: true }), this.cloth, 0, 0, 0, this.torso);
    // skin between neckline and neck
    ball(0.1, this.skin, 0, 0.32, -0.004, this.torso, 1.02, 0.62, 0.72);
    const rim = []; const tmp = body(0.006); for (let i = 0; i <= 60; i++) rim.push(tmp(i / 60, 0.99, new THREE.Vector3()));
    mesh(tube(rim, () => 0.0085, 10), this.waxSmall, 0, 0, 0, this.torso);
    // puff sleeves
    this.sleeves = [-1, 1].map((s) => {
      const g = new THREE.Group(); this.root.add(g);
      mesh(paramSurface(40, 18, (u, v, o) => {
        const a = u * Math.PI * 2, r = (0.034 + 0.034 * Math.sin(Math.PI * Math.min(1, v * 0.86 + 0.1))) * (1 + 0.05 * Math.sin(a * 9) * Math.sin(Math.PI * v));
        return o.set(Math.cos(a) * r, 0.036 - v * 0.125, Math.sin(a) * r);
      }, { closeU: true }), this.cloth, 0, 0, 0, g);
      const cuff = mesh(new THREE.TorusGeometry(0.0445, 0.0075, 10, 32), this.waxSmall, 0, -0.088, 0, g); cuff.rotation.x = Math.PI / 2;
      ball(0.05, this.cloth, 0, 0.012, 0, g);
      return { s, g };
    });
    // skirt, in hip space; re-swept for walk swing
    this.swing = [0, 0, 0];
    this.skirt = mesh(paramSurface(96, 26, (u, v, o) => {
      const a = u * Math.PI * 2, [sx, sz, ph] = this.swing;
      const r = lerp(0.112, 0.25, smooth(v * 0.75) * 0.55 + v * 0.45) + 0.02 * v * v * Math.sin(a * 9 + Math.sin(a * 2) + ph);
      o.set(Math.sin(a) * r + sx * v * v, 0.012 - v * 0.36 + 0.006 * v * Math.sin(a * 9 + ph), Math.cos(a) * r * 0.84 + sz * v * v);
      for (const l of this.legPts || []) { // cloth rides over the thighs
        const k = l(o.y), near = Math.exp(-(((o.x - k.x) / 0.11) ** 2)), f = Math.cos(a);
        if (f > 0) o.z = Math.max(o.z, lerp(o.z, k.z + 0.085, near)); else o.z = Math.min(o.z, lerp(o.z, k.z - 0.085, near));
      }
      return o;
    }, { closeU: true }), this.cloth, 0, 0, 0, this.hips);
    const belt = mesh(paramSurface(60, 8, (u, v, o) => { const a = u * Math.PI * 2, b = 0.128 + 0.006 * Math.sin(Math.PI * v); return o.set(Math.sin(a) * b, -0.025 + v * 0.052, Math.cos(a) * b * 0.79); }, { closeU: true }), this.waxBelt, 0, 0, 0, this.hips);
    belt.castShadow = false;
  }

  buildJewels() {
    const g = gold(), coral = soft(0xc8402a, { rough: 0.35 });
    this.hoops = [-1, 1].map((s) => {
      const p = new THREE.Group(); p.position.set(s * 0.186, -0.05, -0.004); this.head.add(p);
      const h = mesh(new THREE.TorusGeometry(0.034, 0.0042, 12, 40), g, 0, -0.034, 0, p); h.rotation.y = Math.PI / 2 - s * 0.55; return p;
    });
    for (let i = 0; i < 27; i++) {
      const a = (i / 27) * Math.PI * 2, x = Math.sin(a) * 0.07, z = Math.cos(a) * 0.062;
      ball(i % 3 ? 0.0078 : 0.0095, i % 3 ? coral : g, x, 0.397 - 0.024 * Math.max(0, Math.cos(a)) , z - 0.004, this.torso);
    }
    const br = mesh(new THREE.TorusGeometry(0.0295, 0.0052, 10, 30), g, 0, -0.018, 0, this.arms.L.hand.group); br.rotation.x = Math.PI / 2;
  }

  secondary(t) {
    const p = this.pose, e = p.energy || 0;
    for (const { s, g } of this.sleeves) {
      const a = this.arms[s > 0 ? 'L' : 'R']; g.position.copy(a.shoulderPos);
      const d = a.elbow.clone().sub(a.shoulderPos).normalize(); g.quaternion.setFromUnitVectors(new THREE.Vector3(0, -1, 0), d);
    }
    this.swing = [Math.sin(p.phase || 0) * 0.022 * e, -0.03 * e + 0.012 * e * Math.sin((p.phase || 0) * 2), 0.15 * noise(t * 0.5, 8) + (p.phase || 0) * 0.12];
    const hipY = this.hips.position.y, hx = this.hips.position.x;
    this.legPts = Object.values(this.legs).map(({ limb }) => (y) => {
      const q = limb.pts; let i = 0; while (i < q.length - 1 && q[i].y - hipY > y) i++; return { x: q[i].x - hx, z: q[i].z };
    });
    this.skirt.geometry.rebuild();
    this.hoops.forEach((h, i) => { h.rotation.z = -(p.head?.roll || 0) + 0.05 * noise(t * 1.3, i) + 0.16 * e * Math.sin((p.phase || 0) + i); h.rotation.x = 0.12 * e * Math.sin((p.phase || 0) * 2) - (p.head?.pitch || 0); });
    this.tail.rotation.z = -0.28 + 0.03 * noise(t * 1.1, 4) + 0.12 * e * Math.sin((p.phase || 0) * 2);
  }
}
