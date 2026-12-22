import * as THREE from 'three';
import { mesh, paramSurface, tube, ball } from '../engine/geometry.js';
import { soft, gold } from '../engine/materials.js';
import { letterTexture } from '../engine/textures.js';
import { noise } from '../engine/math.js';

/** Envelope: lies in its XY plane, address side +Z, flap hinge along the top edge. */
export class Envelope {
  constructor({ w = 0.25, h = 0.165, color = 0xd9c8a2, seal = 0xb3201a } = {}) {
    this.group = new THREE.Group(); const paper = soft(color, { rough: 0.85, rim: 0.2, side: THREE.DoubleSide });
    mesh(new THREE.BoxGeometry(w, h, 0.006), paper, 0, 0, 0, this.group);
    this.flap = new THREE.Group(); this.flap.position.set(0, h / 2, 0.0035); this.group.add(this.flap);
    const s = new THREE.Shape(); s.moveTo(-w / 2, 0); s.lineTo(w / 2, 0); s.lineTo(0.012, -h * 0.62); s.quadraticCurveTo(0, -h * 0.68, -0.012, -h * 0.62);
    mesh(new THREE.ShapeGeometry(s), soft(0xc9b27e, { rough: 0.85, rim: 0.2, side: THREE.DoubleSide }), 0, 0, 0.001, this.flap).receiveShadow = false;
    const wax = ball(0.019, soft(seal, { rough: 0.3 }), 0, -h * 0.58, 0.004, this.flap, 1, 1, 0.3);
    mesh(new THREE.TorusGeometry(0.011, 0.002, 8, 24), wax.material, 0, -h * 0.58, 0.009, this.flap);
  }
  /** 0 closed, 1 flap fully open. */
  open(k) { this.flap.rotation.x = -k * 2.6; }
}

/** Letter: writing faces +Z. unfold 0..1 opens the upper half; tremble shakes the sheet. */
export class Letter {
  constructor({ w = 0.2, h = 0.27 } = {}) {
    this.w = w; this.h = h; this.k = 1; this.a = 0; this.t = 0;
    this.group = new THREE.Group();
    const f = (dz) => (u, v, o) => {
      const x = (u - 0.5) * w, yy = v - 0.5; let y = yy * h, z = 0.014 * (Math.cos((u - 0.5) * 3) - 1) * 1.2;
      if (yy > 0) { const th = (1 - this.k) * Math.PI * 0.97; z += Math.sin(th) * y; y = Math.cos(th) * y; }
      z += -0.006 * Math.exp(-((yy / 0.05) ** 2)) + this.a * 0.006 * noise(this.t * 15 + u * 2, 2) * (v + 0.2);
      return o.set(x, y, z + dz);
    };
    const front = new THREE.MeshStandardMaterial({ color: 0xc4bcab, map: letterTexture(0.9), roughness: 0.9, side: THREE.DoubleSide });
    const back = new THREE.MeshStandardMaterial({ map: letterTexture(0.13), roughness: 0.9, side: THREE.DoubleSide, emissive: 0xffd9a0, emissiveIntensity: 0.16 });
    this.parts = [mesh(paramSurface(16, 24, f(0.0008)), front, 0, 0, 0, this.group), mesh(paramSurface(16, 24, f(-0.0008)), back, 0, 0, 0, this.group)];
    this.parts[1].castShadow = false; for (const p of this.parts) p.receiveShadow = false;
  }
  set({ unfold = 1, tremble = 0, t = 0 }) { this.k = unfold; this.a = tremble; this.t = t; for (const p of this.parts) p.geometry.rebuild(); }
}

/** Soft leather tote. Origin at the bottom centre; `squash` 0..1 for impacts. */
export class Handbag {
  constructor({ color = 0x9c3d22 } = {}) {
    this.group = new THREE.Group(); const m = soft(color, { rough: 0.45, side: THREE.DoubleSide });
    this.body = mesh(paramSurface(48, 20, (u, v, o) => {
      const a = u * Math.PI * 2, e = (x) => Math.sign(x) * Math.abs(x) ** 0.55, k = v < 0.12 ? Math.sqrt(1 - (1 - v / 0.12) ** 2) : 1;
      return o.set(e(Math.cos(a)) * (0.135 - 0.02 * v) * k, v * 0.2, e(Math.sin(a)) * (0.062 - 0.03 * v) * k);
    }, { closeU: true }), m, 0, 0, 0, this.group);
    ball(0.1, m, 0, 0.19, 0, this.body, 1.1, 0.12, 0.3);
    ball(0.016, gold(), 0, 0.14, 0.047, this.body, 1, 1, 0.5);
    this.handle = new THREE.Group(); this.handle.position.y = 0.195; this.body.add(this.handle);
    const pts = []; for (let i = 0; i <= 24; i++) { const a = (i / 24) * Math.PI; pts.push(new THREE.Vector3(Math.cos(a) * 0.07, Math.sin(a) * 0.12, 0)); }
    mesh(tube(pts, () => 0.0075, 10), m, 0, 0, 0, this.handle);
  }
  set(squash, handleFall) { this.body.scale.set(1 + squash * 0.18, 1 - squash * 0.28, 1 + squash * 0.25); this.handle.rotation.x = handleFall * 1.35; }
}
