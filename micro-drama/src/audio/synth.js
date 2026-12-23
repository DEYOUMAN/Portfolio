// Dependency-free offline synthesiser. Everything is generated, so there is
// nothing to license. Works on stereo Float64 buffers at 48 kHz.
import { rng } from '../engine/math.js';
export const SR = 48000;
export const midi = (n) => 440 * 2 ** ((n - 69) / 12);
const TAU = Math.PI * 2;

export class Track {
  constructor(seconds) { this.n = Math.round(seconds * SR); this.L = new Float64Array(this.n); this.R = new Float64Array(this.n); }
  /** Mix a mono array in at time `at`, gain g, pan -1..1. */
  add(mono, at, g = 1, pan = 0) {
    const o = Math.round(at * SR), l = g * Math.cos((pan + 1) * Math.PI / 4) * Math.SQRT2, r = g * Math.sin((pan + 1) * Math.PI / 4) * Math.SQRT2;
    for (let i = Math.max(0, -o); i < mono.length && i + o < this.n; i++) { this.L[i + o] += mono[i] * l; this.R[i + o] += mono[i] * r; }
    return this;
  }
  mix(t, g = 1) { for (let i = 0; i < Math.min(this.n, t.n); i++) { const k = typeof g === 'function' ? g(i / SR) : g; this.L[i] += t.L[i] * k; this.R[i] += t.R[i] * k; } return this; }
}
export const make = (sec, fn) => { const a = new Float64Array(Math.round(sec * SR)); for (let i = 0; i < a.length; i++) a[i] = fn(i / SR, i); return a; };
export const whiteNoise = (sec, seed) => { const r = rng(seed); return make(sec, () => r() * 2 - 1); };

/** RBJ biquad, in place. freq may be a function of time. */
export function filter(x, type, freq, q = 0.707) {
  let x1 = 0, x2 = 0, y1 = 0, y2 = 0, b0, b1, b2, a1, a2;
  const co = (f) => {
    const w = TAU * Math.min(f, SR * 0.45) / SR, c = Math.cos(w), al = Math.sin(w) / (2 * q), a0 = 1 + al;
    if (type === 'low') { b0 = b2 = (1 - c) / 2 / a0; b1 = (1 - c) / a0; } else if (type === 'high') { b0 = b2 = (1 + c) / 2 / a0; b1 = -(1 + c) / a0; } else { b0 = al / a0; b1 = 0; b2 = -al / a0; }
    a1 = -2 * c / a0; a2 = (1 - al) / a0;
  };
  const dyn = typeof freq === 'function'; co(dyn ? freq(0) : freq);
  for (let i = 0; i < x.length; i++) {
    if (dyn && i % 32 === 0) co(freq(i / SR));
    const v = x[i], y = b0 * v + b1 * x1 + b2 * x2 - a1 * y1 - a2 * y2; x2 = x1; x1 = v; y2 = y1; y1 = y; x[i] = y;
  }
  return x;
}
export const env = (x, fn) => { for (let i = 0; i < x.length; i++) x[i] *= fn(i / SR); return x; };

/** Karplus-Strong string: a kora-like pluck. */
export function pluck(note, sec = 3, seed = 1, bright = 0.5) {
  const f = midi(note), N = Math.floor(SR / f), r = rng(seed), d = new Float64Array(N); let last = 0;
  for (let i = 0; i < N; i++) { last = last * (1 - bright) + (r() * 2 - 1) * bright; d[i] = last; }
  let p = 0, prev = 0; const g = 0.001 ** (1 / (f * sec * 0.9));
  return make(sec, (t) => { const v = d[p], y = (v + prev) * 0.5 * Math.min(0.9995, g + 0.002); prev = v; d[p] = y; p = (p + 1) % N; return v * Math.min(1, t * 900) * Math.min(1, (sec - t) * 6); });
}
/** Warm detuned string-pad voice. */
export function pad(note, sec, { attack = 1.2, release = 1.5, cutoff = 900, seed = 1, trem = 0 } = {}) {
  const r = rng(seed), f = midi(note), v = [-0.006, -0.0022, 0.0025, 0.0061].map((d) => ({ f: f * (1 + d), p: r() }));
  const x = make(sec, (t) => { let s = 0; for (const o of v) { o.p += o.f * (1 + 0.0022 * Math.sin(TAU * 5.1 * t + o.f)) / SR; s += 2 * (o.p - Math.floor(o.p)) - 1; } return s * 0.25 * (1 - trem * (0.5 + 0.5 * Math.sin(TAU * 9.5 * t))); });
  filter(x, 'low', cutoff, 0.8);
  return env(x, (t) => Math.min(1, t / attack) ** 1.5 * Math.min(1, Math.max(0, (sec - t) / release)));
}
export const boom = (f0 = 70, f1 = 32, sec = 2.2, decay = 2.2) => { let p = 0; return make(sec, (t) => { p += (f1 + (f0 - f1) * Math.exp(-t * 14)) / SR; return Math.sin(TAU * p) * Math.exp(-t * decay) * Math.min(1, t * 400); }); };

export function thunder(seed, sec = 5, near = 1) {
  const r = rng(seed), bumps = Array.from({ length: 9 }, () => [r() * 2.4, 0.3 + r() * 0.7, 0.12 + r() * 0.35]);
  const x = filter(filter(whiteNoise(sec, seed + 1), 'low', (t) => 90 + 420 * near * Math.exp(-t * 1.6), 0.6), 'low', 420);
  env(x, (t) => { let a = 0; for (const [c, g, w] of bumps) if (t > c) a += g * Math.exp(-(t - c) / (w * 2.4)) * Math.min(1, (t - c) * 30); return a * Math.min(1, t * 60) * Math.min(1, (sec - t) * 1.2) * 3.2; });
  const crack = env(filter(whiteNoise(0.7, seed + 2), 'band', 1500, 0.5), (t) => near * 1.1 * Math.exp(-t * 11) * (0.6 + 0.4 * Math.sin(t * 190)));
  for (let i = 0; i < crack.length; i++) x[i] += crack[i];
  return x;
}
export function knock(seed, g = 1) {
  const n = env(filter(whiteNoise(0.35, seed), 'band', 420, 1.1), (t) => Math.exp(-t * 60) * 3.2);
  return make(0.35, (t, i) => g * (n[i] + 0.9 * Math.sin(TAU * 128 * t) * Math.exp(-t * 26) + 0.5 * Math.sin(TAU * 213 * t) * Math.exp(-t * 38)) * Math.min(1, t * 1500));
}
export function rain(sec, seed) {
  const T = new Track(sec), r = rng(seed);
  for (const p of [-0.9, 0.9]) { const x = whiteNoise(sec, seed + (p > 0 ? 1 : 2)); filter(x, 'high', 500); filter(x, 'low', 5200); T.add(x, 0, 0.1, p); T.add(filter(whiteNoise(sec, seed + (p > 0 ? 3 : 4)), 'low', 260), 0, 0.22, p); }
  for (let i = 0; i < sec * 46; i++) { const f = 900 + r() * 3200, d = 90 + r() * 200; T.add(make(0.05, (t) => Math.sin(TAU * f * t * (1 + t * 4)) * Math.exp(-t * d)), r() * sec, 0.02 + 0.09 * r() ** 4, r() * 1.6 - 0.8); }
  return T;
}
/** Freeverb-style room. Returns the wet signal only. */
export function reverb(T, { size = 0.84, damp = 0.35, pre = 0.012 } = {}) {
  const out = new Track(T.n / SR), pd = Math.round(pre * SR);
  for (const [src, dst, sp] of [[T.L, out.L, 0], [T.R, out.R, 25]]) {
    const combs = [1214, 1293, 1389, 1475, 1547, 1622, 1694, 1759].map((n) => ({ b: new Float64Array(n + sp), i: 0, s: 0 })), aps = [605, 480, 371, 245].map((n) => ({ b: new Float64Array(n + sp), i: 0 }));
    for (let k = 0; k < T.n; k++) {
      const x = k >= pd ? src[k - pd] * 0.03 : 0; let y = 0;
      for (const c of combs) { const v = c.b[c.i]; c.s = v * (1 - damp) + c.s * damp; c.b[c.i] = x + c.s * size; c.i = (c.i + 1) % c.b.length; y += v; }
      for (const a of aps) { const v = a.b[a.i]; a.b[a.i] = y + v * 0.5; a.i = (a.i + 1) % a.b.length; y = v - y; }
      dst[k] = y;
    }
  }
  return out;
}
/** Normalise to `peak`, soft-limit, return a 16-bit WAV buffer. */
export function wav(T, drive = 1, peak = 0.89) {
  const b = Buffer.alloc(44 + T.n * 4); let m = 0;
  for (const c of [T.L, T.R]) for (let i = 0; i < T.n; i++) { c[i] = Math.tanh(c[i] * drive); m = Math.max(m, Math.abs(c[i])); }
  b.write('RIFF', 0); b.writeUInt32LE(36 + T.n * 4, 4); b.write('WAVEfmt ', 8); b.writeUInt32LE(16, 16); b.writeUInt16LE(1, 20); b.writeUInt16LE(2, 22); b.writeUInt32LE(SR, 24); b.writeUInt32LE(SR * 4, 28); b.writeUInt16LE(4, 32); b.writeUInt16LE(16, 34); b.write('data', 36); b.writeUInt32LE(T.n * 4, 40);
  for (let i = 0; i < T.n; i++) { b.writeInt16LE(Math.round(T.L[i] / m * peak * 32767), 44 + i * 4); b.writeInt16LE(Math.round(T.R[i] / m * peak * 32767), 46 + i * 4); }
  return b;
}
/** Read a 48 kHz mono 16-bit WAV (dialogue) into samples. */
export function readWav(b) {
  if (b.readUInt32LE(24) !== SR || b.readUInt16LE(22) !== 1 || b.readUInt16LE(34) !== 16) throw new Error('dialogue must be 48 kHz mono 16-bit WAV');
  const i = b.indexOf('data', 36) + 8, n = Math.min(b.readUInt32LE(i - 4), b.length - i) >> 1; return Float64Array.from({ length: n }, (_, k) => b.readInt16LE(i + k * 2) / 32768);
}
