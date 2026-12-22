import * as THREE from 'three';
import { paramSurface, tubeFrames, mesh, ball } from '../engine/geometry.js';
import { soft } from '../engine/materials.js';
import { clamp, lerp, smooth } from '../engine/math.js';
import { Face } from './Face.js';

const V = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z);

/** Bend-anywhere limb: a tube re-swept every frame, so elbows never crack. */
class Limb {
  constructor(mat, radius, parent, n = 26) {
    this.n = n; this.radius = radius; this.pts = Array.from({ length: n + 1 }, () => V());
    this.fr = null;
    this.geo = paramSurface(18, n, (u, v, o) => {
      if (!this.fr) return o.set(0, 0, 0);
      const i = Math.round(v * n), a = u * Math.PI * 2, r = radius(v);
      return o.copy(this.pts[i]).addScaledVector(this.fr[i].n, Math.cos(a) * r).addScaledVector(this.fr[i].b, Math.sin(a) * r);
    }, { closeU: true });
    this.mesh = mesh(this.geo, mat, 0, 0, 0, parent); this.mesh.frustumCulled = false;
  }
  set(a, j, b) {
    const p1 = a.clone().lerp(j, 0.68), p2 = j.clone().lerp(b, 0.32);
    for (let i = 0; i <= this.n; i++) {
      const s = i / this.n;
      if (s < 0.34) this.pts[i].lerpVectors(a, p1, s / 0.34);
      else if (s > 0.66) this.pts[i].lerpVectors(p2, b, (s - 0.66) / 0.34);
      else { const k = (s - 0.34) / 0.32; this.pts[i].copy(p1).multiplyScalar((1 - k) ** 2).addScaledVector(j, 2 * k * (1 - k)).addScaledVector(p2, k * k); }
    }
    this.fr = tubeFrames(this.pts).frames; this.geo.rebuild();
  }
}

/** Two-bone IK. Returns the joint; clamps `target` into reach (in place). */
export function solveIK(root, target, l1, l2, pole) {
  const d = target.clone().sub(root); let L = d.length(); const max = (l1 + l2) * 0.995;
  if (L > max) { target.copy(root).addScaledVector(d, max / L); L = max; }
  d.normalize();
  const a = (l1 * l1 - l2 * l2 + L * L) / (2 * L), h = Math.sqrt(Math.max(0, l1 * l1 - a * a));
  const p = pole.clone().addScaledVector(d, -pole.dot(d)).normalize();
  return root.clone().addScaledVector(d, a).addScaledVector(p, h);
}

/**
 * Hand space: wrist at the origin, fingers along +Y, palm facing +Z.
 */
class Hand {
  constructor(side, skin, nail, parent) {
    this.group = new THREE.Group(); parent.add(this.group);
    const th = side < 0 ? 1 : -1; // her right hand (-x) has its thumb on +X
    ball(0.034, skin, 0, 0.037, 0, this.group, 0.98, 1.2, 0.56);
    ball(0.024, skin, 0, 0.002, 0, this.group, 0.95, 1.1, 0.85);
    const cap = (r, l, parent, y) => mesh(new THREE.CapsuleGeometry(r, l, 6, 14), skin, 0, y, 0, parent);
    const finger = (x, y, r, l, spread) => {
      const a = new THREE.Group(); a.position.set(x, y, 0); a.rotation.z = spread; this.group.add(a); cap(r, l, a, l / 2);
      const b = new THREE.Group(); b.position.y = l; a.add(b); cap(r * 0.94, l * 0.85, b, l * 0.42);
      if (nail) { const n = ball(r * 0.8, nail, 0, l * 0.86, -r * 0.55, b, 0.85, 1.15, 0.5); n.castShadow = false; }
      return [a, b];
    };
    this.fingers = [0, 1, 2, 3].map((i) => finger(th * (0.0235 - i * 0.0158), 0.066 - (i === 3 ? 0.007 : i === 0 ? 0.002 : 0), 0.0098 - (i === 3 ? 0.0012 : 0), [0.028, 0.031, 0.029, 0.023][i], -th * (0.09 - i * 0.06)));
    this.thumb = finger(th * 0.026, 0.02, 0.0108, 0.026, -th * 0.75); this.th = th;
    this.curl(0.35);
  }
  curl(c, thumb = c) {
    this.fingers.forEach(([a, b], i) => { a.rotation.x = c * (1.15 + i * 0.07); b.rotation.x = c * 1.35; });
    this.thumb[0].rotation.x = thumb * 0.8; this.thumb[1].rotation.x = thumb * 0.7;
  }
}

export const HAND_DOWN = { curl: 0.35 };

/**
 * Base humanoid. Subclass it, pass a config, and add hair/clothes in dress().
 *
 * Usage per frame:
 *   ch.pose = { pos, heading, bob, lean, twist, sway, head: {yaw,pitch,roll}, arms: {L,R}, feet: {L,R} }
 *   ch.face = { browInner: 1, ... }     // see NEUTRAL_FACE
 *   ch.update(t)
 * arm = { at: [x,y,z], fingers?: [dir], palm?: [dir], pole?: [dir], curl, thumb } in the character's own space
 * (origin between the feet, +Z forward, +X = the character's left).
 */
export class Character {
  constructor(cfg = {}) {
    this.cfg = { skin: 0x8a5230, nail: null, scale: 1, hip: 0.74, shoulder: [0.15, 0.335, -0.005], upperArm: 0.225, foreArm: 0.215, thigh: 0.34, shin: 0.335, headY: 0.625, shoe: 0xb4532a, face: {}, ...cfg };
    const c = this.cfg;
    this.root = new THREE.Group(); this.root.scale.setScalar(c.scale);
    this.hips = new THREE.Group(); this.root.add(this.hips);
    this.torso = new THREE.Group(); this.hips.add(this.torso);
    this.headPivot = new THREE.Group(); this.headPivot.position.set(0, c.headY - 0.17, 0.0); this.torso.add(this.headPivot);
    this.rig = new Face({ skin: c.skin, ...c.face }); this.head = this.rig.group; this.head.position.set(0, 0.185, 0.018); this.headPivot.add(this.head);
    const skin = this.skin = this.rig.skinMat;
    // neck and upper chest
    this.neck = new Limb(skin, (v) => lerp(0.062, 0.05, smooth(v * 1.6)), this.torso, 12);
    const nail = c.nail ? soft(c.nail, { rough: 0.25, rim: 0 }) : null;
    const armR = (v) => lerp(0.043, 0.0255, v ** 0.9) + 0.005 * Math.exp(-(((v - 0.62) / 0.14) ** 2));
    this.arms = { L: { s: 1 }, R: { s: -1 } }; this.legs = { L: { s: 1 }, R: { s: -1 } };
    for (const k of ['L', 'R']) {
      const a = this.arms[k]; a.limb = new Limb(skin, armR, this.root); a.hand = new Hand(a.s, skin, nail, this.root);
      const l = this.legs[k]; l.limb = new Limb(skin, (v) => lerp(0.068, 0.034, v ** 0.8) + 0.008 * Math.exp(-(((v - 0.68) / 0.13) ** 2)), this.root);
      l.foot = new THREE.Group(); this.root.add(l.foot);
      const shoe = soft(c.shoe, { rough: 0.45 });
      ball(0.05, skin, 0, 0.0, 0.03, l.foot, 0.78, 0.62, 1.7);
      ball(0.054, shoe, 0, -0.027, 0.032, l.foot, 0.9, 0.3, 1.85);
      const strap = mesh(new THREE.TorusGeometry(0.036, 0.009, 10, 24), shoe, 0, 0.0, 0.06, l.foot); strap.scale.y = 0.95;
    }
    this.pose = {}; this.face = {};
    this.dress();
  }
  dress() {}
  secondary() {} // hook for cloth / jewellery motion

  update(t) {
    const c = this.cfg, p = this.pose, h = p.head || {};
    this.root.position.fromArray(p.pos || [0, 0, 0]); this.root.rotation.y = p.heading || 0;
    this.hips.position.set(p.sway || 0, c.hip + (p.bob || 0), 0);
    this.torso.rotation.set(p.lean || 0, p.twist || 0, p.tilt || 0, 'YXZ');
    const br = p.breath || 0; this.torso.scale.set(1 + br * 0.012, 1 + br * 0.008, 1 + br * 0.03);
    this.headPivot.rotation.set(h.pitch || 0, h.yaw || 0, h.roll || 0, 'YXZ');
    const up = V(0, 0.2, 0.0).applyEuler(new THREE.Euler((h.pitch || 0) * 0.4, 0, (h.roll || 0) * 0.5));
    this.neck.set(V(0, c.shoulder[1] - 0.03, -0.012), V(0, c.shoulder[1] + 0.05, -0.008), V(0, c.headY - 0.17, 0).add(up.multiplyScalar(0.42)));
    this.root.updateMatrixWorld(true);
    const inv = this.root.matrixWorld.clone().invert(), toRoot = (o, v) => v.applyMatrix4(o.matrixWorld).applyMatrix4(inv);
    for (const k of ['L', 'R']) {
      const a = this.arms[k], q = { at: [a.s * 0.225, 0.69, 0.05], curl: 0.35, ...((p.arms || {})[k] || {}) };
      const sh = toRoot(this.torso, V(a.s * c.shoulder[0], c.shoulder[1] + (q.shrug || 0), c.shoulder[2])), wr = V(...q.at);
      const el = solveIK(sh, wr, c.upperArm, c.foreArm, V(...(q.pole || [a.s * 0.55, -0.35, -0.8])));
      a.limb.set(sh, el, wr); a.elbow = el; a.shoulderPos = sh;
      const fd = q.fingers ? V(...q.fingers) : wr.clone().sub(el); fd.normalize();
      const pd = q.palm ? V(...q.palm) : V(-a.s, 0, 0.12); pd.addScaledVector(fd, -pd.dot(fd)).normalize();
      a.hand.group.position.copy(wr); a.hand.group.quaternion.setFromRotationMatrix(new THREE.Matrix4().makeBasis(fd.clone().cross(pd), fd, pd));
      a.hand.curl(q.curl, q.thumb ?? q.curl);
      const l = this.legs[k], f = { at: [l.s * 0.07, 0.045, 0], pitch: 0, ...((p.feet || {})[k] || {}) };
      const hip = V(l.s * 0.07 + (p.sway || 0), c.hip - 0.02 + (p.bob || 0), 0), an = V(f.at[0], f.at[1] + 0.02, f.at[2]);
      l.limb.set(hip, solveIK(hip, an, c.thigh, c.shin, V(0, 0, 1)), an); l.foot.position.set(f.at[0], f.at[1], f.at[2]); l.foot.rotation.x = f.pitch;
    }
    this.rig.set(this.face, t);
    this.secondary(t);
    this.root.updateMatrixWorld(true);
  }

  /** Head centre in world space, for cameras and focus. */
  headWorld() { return this.head.getWorldPosition(V()); }
}

/** Procedural walk along a straight or curved path. `s` = metres travelled. */
export function walkFeet(s, total, stride = 0.3) {
  // plant positions are symmetrical at both ends, so she starts and stops with feet together
  const n = Math.max(1, Math.round(total / stride)), L = total / n, u = clamp(s / total) * n;
  const foot = (odd) => {
    let from = 0, to = 0, k = 0;
    const i = Math.min(n - 1, Math.floor(u)), f = u >= n ? 1 : u - i, mine = i % 2 === odd;
    const plantAt = (step) => (step < 0 ? 0 : Math.min(total, (step + 1) * L + (step === n - 1 ? 0 : L * 0.5)));
    if (mine) { from = plantAt(i - 2); to = plantAt(i); k = f; } else { from = to = plantAt(i - 1); }
    if (i === n - 1 && !mine && f > 0) { from = plantAt(i - 1); to = total; k = f; }
    const e = smooth(k);
    return { s: lerp(from, to, e), lift: Math.sin(Math.PI * k) * 0.055 * (to > from ? 1 : 0), pitch: (to > from ? 1 : 0) * Math.sin(Math.PI * 2 * k) * 0.35 };
  };
  const moving = s > 0.001 && s < total - 0.001 ? 1 : 0;
  return { L: foot(0), R: foot(1), bob: -Math.abs(Math.cos(Math.PI * u)) * 0.012 * moving, sway: Math.sin(Math.PI * u) * 0.012 * moving, phase: Math.PI * u, moving };
}
