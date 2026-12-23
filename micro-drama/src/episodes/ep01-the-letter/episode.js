import * as THREE from 'three';
import '@fontsource/dm-serif-display/latin-400-italic.css';
import { AbidjanApartment } from '../../sets/AbidjanApartment.js';
import { Awa } from '../../characters/Awa.js';
import { walkFeet } from '../../characters/Character.js';
import { Envelope, Letter, Handbag } from '../../props/letter.js';
import { track, ramp, window4, clamp, lerp, noise, lightning } from '../../engine/math.js';
import { speak } from '../../audio/speech.js';
import { CUES as C } from './cues.js';

const V = (...a) => new THREE.Vector3(...a);
export const meta = { id: 'ep01-the-letter', title: 'The Letter', duration: C.duration, fps: 30, width: 1080, height: 1920 };

export async function create(stage) {
  await document.fonts.load('italic 150px "DM Serif Display"');
  const scene = new THREE.Scene(); scene.background = new THREE.Color(0x05060c);
  const set = new AbidjanApartment(), awa = new Awa(), env = new Envelope(), letter = new Letter(), bag = new Handbag();
  scene.add(set.group, awa.root, env.group, letter.group, bag.group);
  const camera = new THREE.PerspectiveCamera(40, meta.width / meta.height, 0.1, 40);
  // actor key light: follows the shot, not the set
  const key = new THREE.SpotLight(0xffdcb8, 6, 8, 0.5, 0.9, 1.4); key.castShadow = true; key.shadow.mapSize.set(1024, 1024); key.shadow.bias = -0.0005; key.shadow.normalBias = 0.01; key.shadow.radius = 2.5;
  const rim = new THREE.SpotLight(0x7fa4ff, 5, 7, 0.5, 0.9, 1.4); const doorLight = new THREE.SpotLight(0xffb878, 0, 5, 0.5, 1, 1.2); doorLight.position.set(-0.7, 2.6, -0.5); doorLight.target.position.set(-0.95, 0.9, -2.2);
  scene.add(key, key.target, rim, rim.target, doorLight, doorLight.target);
  stage.setTitle((g, W, H) => {
    g.textAlign = 'center'; g.font = 'italic 150px "DM Serif Display"'; g.fillStyle = '#f7e6c4'; g.shadowColor = 'rgba(243,160,40,.55)'; g.shadowBlur = 44;
    g.fillText('Episode 2...', W / 2, H * 0.49);
  });

  // ---- blocking -----------------------------------------------------------
  const P0 = V(-0.95, 0, -2.75), P1 = V(-0.5, 0, -1.05), P2 = V(0.42, 0, -0.12); // doorway -> bag drop -> table
  const d1 = P0.distanceTo(P1), d2 = P1.distanceTo(P2), h1 = Math.atan2(P1.x - P0.x, P1.z - P0.z), h2 = Math.atan2(P2.x - P1.x, P2.z - P1.z);
  const walk1 = track([[0, 0.2], [1.75, d1, 'out']]), walk2 = track([[3.55, 0], [4.85, d2]]);
  const heading = track([[0, h1], [1.4, h1], [1.9, 0.12], [3.3, 0.25], [3.8, h2], [4.45, h2], [4.95, 0]]);

  // props in table space (relative to P2)
  const envRest = [0.0, 0.7685, 0.31], envBack = [0.17, 0.7685, 0.3];
  const envPos = track([[C.grab, envRest], [6.3, [-0.015, 1.02, 0.29]], [8.3, [-0.015, 1.0, 0.29]], [9.0, envBack]]);
  const envTilt = track([[C.grab, -Math.PI / 2], [6.3, -2.55 + Math.PI], [8.3, -2.6 + Math.PI], [9.0, -Math.PI / 2]]); // about X
  const envYaw = track([[C.grab, 0.18], [6.3, 0], [8.3, 0], [9.0, -0.35]]);
  const letPos = track([[C.pull, [0, 1.01, 0.285]], [8.4, [0.0, 1.15, 0.27]], [9.2, [0, 1.06, 0.285]], [14.5, [0, 1.075, 0.275]], [16.5, [0, 1.03, 0.27]], [22, [0, 0.99, 0.26]], [25.4, [0, 0.99, 0.26]], [26, [0, 0.95, 0.26]]]);

  function animate(t) {
    const flash = lightning(t, C.lightning);
    const after = (a) => clamp(t - a, 0, 99);
    // ---- body position
    const onTwo = t >= 3.55, s = onTwo ? walk2(t) : walk1(t), total = onTwo ? d2 : d1, w = walkFeet(s, total, 0.27);
    const from = onTwo ? P1 : P0, to = onTwo ? P2 : P1, pos = from.clone().lerp(to, s / total);
    const H = heading(t), local = (q) => { const p = from.clone().lerp(to, q / total).sub(pos); return p.applyAxisAngle(V(0, 1, 0), -H); };
    const foot = (f, sd) => { const p = local(f.s); return { at: [p.x + sd * 0.07, 0.045 + f.lift, p.z], pitch: f.pitch }; };
    const energy = w.moving * (onTwo ? window4(t, 3.55, 3.85, 4.5, 4.85) : 1 - ramp(t, 1.35, 1.75));
    const swing = Math.sin(w.phase) * energy;

    // ---- arms
    const rest = (sd, k) => [sd * 0.215, 0.7 + Math.abs(k) * 0.015, 0.05 + k * 0.13];
    const mix = (a, b, k) => a.map((v, i) => lerp(v, b[i], k));
    const arms = { L: { at: rest(1, -swing), curl: 0.4 }, R: { at: rest(-1, swing), curl: 0.4 } };
    const carry = 1 - ramp(t, C.bagDrop - 0.05, C.bagDrop + 0.5);
    if (carry > 0) { arms.R.at = mix(arms.R.at, [-0.25, 0.71, 0.05 + swing * 0.03], carry); arms.R.curl = lerp(0.4, 1.15, carry); arms.R.fingers = [-0.04, -1, 0.05]; arms.R.palm = [1, 0, 0]; }
    const gasp = window4(t, C.seesEnvelope, 3.25, 3.6, 4.1); // hand to chest
    if (gasp > 0) { arms.L.at = mix(arms.L.at, [0.05, 1.0, 0.17], gasp); arms.L.fingers = mix([0.05, -1, 0.1], [-0.85, 0.5, 0.05], gasp); arms.L.palm = mix([-1, 0, 0.1], [0, 0.05, -1], gasp); }

    // ---- envelope
    const E = envPos(t); env.group.position.set(P2.x + E[0], E[1], P2.z + E[2]); env.group.rotation.set(envTilt(t), 0, 0); env.group.rotateZ(envYaw(t));
    // seal faces up on the table, and faces her once lifted
    if (t > C.grab) env.group.rotateY(Math.PI * ramp(t, C.grab + 0.15, 6.25) * (1 - ramp(t, 8.35, 8.9)));
    env.open(ramp(t, C.flap, C.flap + 0.55));

    // ---- letter
    const trem = ramp(t, C.shock, C.shock + 1.2) * (1 - 0.35 * ramp(t, 24, 25)), shake = V(noise(t * 13, 1), noise(t * 15, 2), noise(t * 11, 3)).multiplyScalar(0.0055 * trem);
    const Lp = letPos(t); letter.group.visible = t > C.pull;
    letter.group.position.set(P2.x + Lp[0] + shake.x, Lp[1] + shake.y, P2.z + Lp[2] + shake.z);
    letter.group.rotation.set(-0.62 + 0.03 * noise(t * 14, 4) * trem, Math.PI, 0.05 * noise(t * 12, 7) * trem, 'YXZ');
    letter.set({ unfold: ramp(t, C.unfold, C.unfold + 0.75), tremble: trem, t });
    const loc = (o, x, y, z) => { o.updateMatrixWorld(true); return V(x, y, z).applyMatrix4(o.matrixWorld).sub(P2).toArray(); };

    // reach, then hold the envelope in the right hand
    const holdE = window4(t, 4.75, C.grab, 8.75, 9.15), up = window4(t, C.grab, 6.2, 8.3, 9.0);
    if (holdE > 0) {
      const g = E, onTable = [g[0] - 0.115, g[1] + 0.035, g[2] - 0.06], held = [g[0] - 0.135, g[1] - 0.075, g[2] - 0.005];
      const reach = mix(onTable, held, up), arc = Math.sin(Math.PI * clamp(holdE)) * 0.1;
      arms.R.at = mix(arms.R.at, reach, holdE); arms.R.at[1] += arc;
      arms.R.fingers = mix([0.2, -0.15, 1], [0.75, 0.6, 0.25], up); arms.R.palm = mix([0.15, -1, 0], [0.1, 0.25, -1], up); arms.R.curl = lerp(0.25, 0.35, up); arms.R.thumb = 0.5;
    }
    // left hand: open flap, pull the letter, unfold
    const lh = track([[5.9, 0], [6.7, 1], [9.4, 1]])(t);
    if (lh > 0) {
      const q = track([[6.5, [0.13, 0.95, 0.27]], [C.flap, [0.075, 1.0, 0.24]], [7.4, [0.085, 1.09, 0.23]], [C.pull, [0.07, 1.03, 0.235]], [8.4, [0.085, 1.13, 0.225]], [9.05, [0.125, 1.0, 0.265]]])(t);
      arms.L.at = mix(arms.L.at, q, lh); arms.L.fingers = mix([0, -1, 0.2], [-0.72, 0.6, 0.3], lh); arms.L.palm = mix([-1, 0, 0], [-0.1, 0.25, -1], lh); arms.L.curl = 0.4; arms.L.thumb = 0.6;
    }
    // both hands on the letter
    const holdL = ramp(t, 8.8, 9.45);
    if (holdL > 0) for (const [k, sd] of [['R', -1], ['L', 1]]) {
      const g = loc(letter.group, -sd * 0.128, -0.105, -0.022);
      arms[k].at = mix(arms[k].at, g, k === 'R' ? ramp(t, 9.05, 9.6) : holdL);
      arms[k].fingers = [-sd * 0.62, 0.72, 0.32]; arms[k].palm = [-sd * 0.1, 0.35, -1]; arms[k].curl = 0.3; arms[k].thumb = 0.75;
    }

    // ---- head, gaze and acting
    const head = {
      yaw: track([[0, 0.0], [1.6, -0.05], [2.4, -0.35], [2.85, -0.3], [3.12, 0.62], [3.7, 0.4], [4.8, 0], [C.knocks[0] + 0.12, 0], [25.75, -0.16], [26.3, -0.1], [27.0, -0.2], [27.45, -0.62]])(t),
      pitch: track([[0, 0.02], [1.9, 0.05], [2.4, 0.3], [2.85, 0.25], [3.12, 0.14], [4.0, 0.28], [5.2, 0.3], [6.2, 0.3], [9.4, 0.26], [11.0, 0.24], [11.6, 0.1], [14, 0.13], [16.6, 0.04], [18.5, 0.12], [21.8, 0.16], [22.1, 0.06], [24.5, 0.17], [C.knocks[0] + 0.08, 0.17], [25.7, -0.05], [27.3, -0.04]])(t),
      roll: track([[2.9, 0], [3.2, -0.05], [4, 0], [16, 0], [19, 0.06], [22, -0.03], [25.2, 0.05], [25.6, 0]])(t),
    };
    const crying = ramp(t, 17.6, 20) * (1 - ramp(t, 25.35, 25.6)), sob = crying * Math.max(0, Math.sin(t * 5.2) * Math.sin(t * 1.7 + 1)) ** 2;
    head.pitch += 0.012 * noise(t * 0.8, 11) + sob * 0.03; head.yaw += 0.02 * noise(t * 0.5, 12); head.roll += 0.012 * noise(t * 0.6, 13);
    const scan = window4(t, 9.7, 10, 11, 11.2) * Math.asin(Math.sin(t * 7)) * 0.13;
    const face = {
      gazeX: scan + track([[2.4, -0.1], [2.9, -0.1], [3.05, 0.4], [3.5, 0.15], [4.5, 0], [25.35, 0], [25.45, -0.28], [26.3, -0.2], [27.0, -0.3], [27.15, -0.45]])(t),
      gazeY: track([[2, 0], [2.4, -0.3], [2.95, -0.2], [3.2, -0.22], [5, -0.4], [9.6, -0.42], [11, -0.44], [14, -0.4], [16.7, -0.15], [18.6, -0.3], [21.9, -0.34], [22.05, -0.05], [22.8, -0.3], [25.35, -0.36], [25.45, 0.03]])(t),
      browInner: track([[2.95, 0.1], [3.12, 0.75], [4.2, 0.5], [9.5, 0.1], [10.6, 0.0], [11.5, 0.75], [15, 0.8], [16.6, 0.85], [18.5, 1.15], [25.3, 1.2], [25.45, 1.0], [27.4, 1.1]])(t),
      browMid: track([[2.95, 0], [3.12, 0.6], [4.2, 0.2], [10.6, -0.1], [11.4, 0.7], [16.8, 0.8], [18.6, 0.05], [25.35, 0], [25.45, 0.8]])(t),
      browOuter: track([[2.95, 0.1], [3.12, 0.7], [4.2, 0.2], [10.6, 0], [11.4, 0.8], [16.8, 0.7], [18.8, -0.5], [25.35, -0.5], [25.45, 0.5]])(t),
      browKnit: track([[2.9, 0], [4.5, 0.4], [10.6, 0.7], [11.4, 0.2], [16.8, 0.35], [18.6, 1], [25.35, 1], [25.5, 0.5]])(t),
      lid: track([[0, 1], [2.4, 0.85], [2.95, 0.9], [3.1, 1.5], [3.7, 1.15], [5, 0.92], [10.8, 0.9], [11.4, 1.45], [14.5, 1.3], [16.6, 1.4], [16.75, 1.6], [17.6, 1.25], [18.7, 0.82], [21.85, 0.76], [22.0, 1.15], [23, 0.74], [25.32, 0.7], [25.45, 1.55], [26.4, 1.35], [26.98, 1.35], [27.1, 1.65]])(t),
      lidLow: track([[17, 0], [18.8, 0.55], [21.8, 0.6], [22, 0.3], [23.2, 0.7], [25.3, 0.6], [25.45, 0.05]])(t),
      lidSad: track([[10.5, 0], [12, 0.3], [18, 0.4], [19, 0.9], [25.35, 0.9], [25.5, 0.5]])(t),
      mouthOpen: track([[2.95, 0], [3.12, 0.75], [3.8, 0.3], [4.8, 0], [11, 0], [11.6, 0.5], [13, 0.3], [15.5, 0.35], [16.75, 0.85], [17.7, 0.4], [18.8, 0.12], [20.6, 0.35], [21.8, 0.15], [22.05, 0.5], [23.4, 0.25], [25.3, 0.2], [25.45, 0.55], [26.6, 0.3], [27.05, 0.75]])(t) + sob * 0.35,
      mouthSmile: track([[0, 0.25], [2.4, 0.05], [3.1, -0.1], [10.5, -0.15], [11.6, -0.4], [16.8, -0.35], [18.8, -0.95], [25.3, -1], [25.5, -0.35]])(t),
      mouthWidth: track([[11, 0], [11.6, -0.25], [16.8, -0.3], [18.8, 0.25], [25.3, 0.3], [25.5, -0.2]])(t),
      lipPush: crying * 0.8, lipTremble: ramp(t, 15.5, 17) * 0.6 + crying * 0.9,
      wet: ramp(t, 13.5, 18), tears: C.tears.map((d) => ({ side: d.side, p: clamp(after(d.at) / d.dur) ** 1.3 })),
    };
    // dialogue
    for (const line of C.lines) {
      const m = speak(line, t); if (!m.k) continue;
      face.mouthOpen = lerp(face.mouthOpen, m.open, m.k); face.mouthWidth = lerp(face.mouthWidth, m.width, m.k); face.mouthSmile = lerp(face.mouthSmile, -0.2, m.k);
    }
    head.yaw += 0.075 * Math.sin((t - 12.45) * 5.2) * window4(t, 12.4, 12.8, 13.9, 14.7); // "non"
    // blinks
    for (const b of [1.3, 2.62, 4.3, 6.0, 8.0, 9.3, 12.9, 15.6, 18.15, 19.8, 21.4, 23.2, 24.6, 26.25]) face.lid *= 1 - window4(t, b - 0.08, b - 0.01, b + 0.03, b + 0.15);

    awa.pose = {
      pos: pos.toArray(), heading: H, bob: w.bob, sway: w.sway, phase: w.phase, energy,
      lean: 0.04 + track([[1.6, 0.03], [2.15, 0.12], [2.9, 0.08], [3.15, -0.06], [4, 0.03], [4.8, 0.1], [C.grab, 0.2], [6.2, 0.03], [11, 0.02], [11.7, -0.05], [18, 0], [21.5, 0.07], [25.3, 0.07], [25.55, -0.05]])(t),
      twist: -swing * 0.12 + track([[4.8, 0], [C.grab, 0.12], [6.2, 0], [26.9, 0], [27.5, -0.12]])(t), tilt: swing * 0.02,
      breath: 0.5 * Math.sin(t * 2) + (ramp(t, 11, 12) + crying) * 0.7 * Math.sin(t * 5.4), head, arms, feet: { L: foot(w.L, 1), R: foot(w.R, -1) },
    };
    for (const a of Object.values(arms)) a.shrug = sob * 0.014 + ramp(t, 11, 12) * 0.006;
    awa.face = face; awa.update(t);

    // ---- bag: held, dropped, one soft bounce
    const floor = [-0.77, 0, -0.93], grip = awa.arms.R.hand.group.localToWorld(V(0, 0.075, 0.018));
    const relY = 0.7 - 0.31;
    if (t < C.bagDrop) { bag.group.position.set(grip.x, grip.y - 0.31, grip.z); bag.group.rotation.set(swing * 0.12, H + Math.PI / 2, 0); bag.set(0, 0); } else {
      const k = clamp((t - C.bagDrop) / (C.bagLand - C.bagDrop)), d = t - C.bagLand, g0 = [-0.76, relY - 0.12, -0.98];
      const bounce = d > 0 && d < 0.22 ? 0.035 * Math.sin(Math.PI * d / 0.22) : 0;
      bag.group.position.set(lerp(g0[0], floor[0], k), Math.max(0, lerp(g0[1], 0, k * k)) + bounce, lerp(g0[2], floor[2], k));
      bag.group.rotation.set(0, 0.12 + Math.PI / 2 - 0.9 * k, 0); bag.set(d > 0 ? 0.9 * Math.exp(-d * 9) * Math.cos(d * 22) + 0.1 : 0, ramp(d, 0, 0.35));
    }

    set.update(t, { door: track([[0, 0.62], [0.35, 1], [1.05, 1], [C.doorShut, 0, 'in']])(t), flash, visitor: ramp(t, 24.6, 25.1), rattle: C.knocks.reduce((a, c) => a + (t >= c ? Math.exp(-(t - c) * 22) : 0), 0) });
    return { flash };
  }

  // ---- camera ---------------------------------------------------------------
  function shoot(t) {
    doorLight.intensity = 0;
    let cam, look, fov, focus = null, range = 1, aperture = 0, keyI = 6, keyAt, rimI = 5, exposure = 1.0;
    const head = awa.headWorld(), hand = V(0.012 * noise(t * 0.45, 31), 0.01 * noise(t * 0.5, 32), 0); // hand-held breath
    if (t < 5) { // 1. wide
      const k = ramp(t, 0, 5.2);
      cam = V(lerp(-0.12, 0.08, k), lerp(1.5, 1.6, k), lerp(4.5, 3.95, k)); look = V(lerp(-0.3, 0.0, k), lerp(1.2, 1.08, k), -0.8); fov = 41;
      keyI = 13; keyAt = V(-1.2, 2.5, 2.4); exposure = 1.18;
    } else if (t < 15) { // 2. slow push-in
      const k = (t - 5) / 10, e = k * k * (3 - 2 * k) * 0.6 + k * 0.4;
      cam = V(lerp(0.12, 0.34, e), lerp(1.66, 1.36, e), lerp(3.05, 1.72, e)); look = V(lerp(0.36, 0.42, e), lerp(1.08, 1.235, e), -0.05); fov = lerp(36, 34, e);
      aperture = 0.55 * ramp(t, 5, 9); range = 0.45; keyI = 5.5; keyAt = V(-0.7, 2.0, 1.7);
    } else if (t < 25) { // 3. close-up
      const k = (t - 15) / 10;
      cam = V(lerp(0.24, 0.33, k), lerp(1.36, 1.35, k), lerp(1.62, 1.36, k)); look = V(lerp(0.43, 0.425, k), lerp(1.425, 1.41, k), -0.1); fov = 30;
      aperture = 0.95; range = 0.22; keyI = 4.2; keyAt = V(-0.55, 1.75, 1.5); hand.multiplyScalar(0.6);
    } else { // 4. knock: over her shoulder line to the door
      const k = ramp(t, 25, 28), rack = ramp(t, 26.35, 26.85);
      cam = V(lerp(1.0, 0.95, k), 1.47, lerp(1.72, 1.55, k)); look = V(lerp(0.05, -0.04, k), 1.27, -0.75); fov = 41; doorLight.intensity = 5;
      focus = lerp(cam.distanceTo(head) - 0.14, cam.distanceTo(set.anchors.door), rack * 0.8); aperture = 0.8 - 0.35 * rack; range = 0.3; keyI = 4.6; keyAt = V(0.2, 1.8, 1.7);
      const j = C.knocks.reduce((a, c) => a + (t > c ? Math.exp(-(t - c) * 16) : 0), 0) * 0.004; hand.y += j * Math.sin(t * 90); hand.x += j * Math.cos(t * 77);
    }
    camera.position.copy(cam).add(hand); camera.fov = fov; camera.updateProjectionMatrix(); camera.lookAt(look.add(hand.multiplyScalar(0.5)));
    key.position.copy(keyAt); key.intensity = keyI; key.angle = t < 5 ? 0.68 : 0.5; if (t < 5) key.target.position.set(-0.25, 1.1, -0.9); else key.target.position.copy(head).y -= 0.12;
    rim.position.set(head.x + 0.7, head.y + 0.75, head.z - 1.5); rim.intensity = rimI; rim.target.position.copy(head);
    return { focus: focus ?? camera.position.distanceTo(head) - 0.14, range, aperture, exposure };
  }

  return {
    scene, camera, awa, set,
    render(t) {
      const { flash } = animate(t), lens = shoot(t);
      rim.intensity += flash * 26;
      stage.render(scene, camera, { ...lens, flash, time: t, fade: t < C.black ? ramp(t, -0.25, 0.3) : 0, title: ramp(t, C.title, C.title + 0.55) * (1 - ramp(t, 29.55, 29.97)) });
    },
  };
}
