// Small deterministic helpers. Everything in an episode is a pure function of
// time, so frames can be rendered in any order and by several browsers at once.
export const clamp = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x));
export const lerp = (a, b, k) => a + (b - a) * k;
export const smooth = (x) => { x = clamp(x); return x * x * (3 - 2 * x); };
export const ramp = (t, a, b) => smooth((t - a) / (b - a));
/** 0 -> 1 -> 0 : rises over [a,b], falls over [c,d]. */
export const window4 = (t, a, b, c, d) => ramp(t, a, b) * (1 - ramp(t, c, d));

const EASES = {
  smooth,
  linear: (x) => clamp(x),
  hold: () => 0,
  in: (x) => clamp(x) ** 2,
  out: (x) => 1 - (1 - clamp(x)) ** 2,
  snap: (x) => 1 - (1 - clamp(x)) ** 4,
};

/**
 * Keyframe track. keys: [[time, value, easeIntoThisKey?], ...]
 * value is a number or an array of numbers.
 */
export function track(keys) {
  return (t) => {
    if (t <= keys[0][0]) return keys[0][1];
    for (let i = 1; i < keys.length; i++) {
      const [t1, v1, e] = keys[i];
      if (t < t1) {
        const [t0, v0] = keys[i - 1];
        const k = EASES[e || 'smooth']((t - t0) / (t1 - t0));
        return Array.isArray(v0) ? v0.map((v, j) => lerp(v, v1[j], k)) : lerp(v0, v1, k);
      }
    }
    return keys[keys.length - 1][1];
  };
}

export function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const hash = (n) => { const s = Math.sin(n * 127.1 + 311.7) * 43758.5453; return s - Math.floor(s); };
/** Smooth 1D noise in [-1, 1]. */
export function noise(x, seed = 0) {
  const i = Math.floor(x), f = smooth(x - i);
  return lerp(hash(i + seed * 57.3), hash(i + 1 + seed * 57.3), f) * 2 - 1;
}

/** Lightning brightness (0..~1) with a natural double flicker. */
export function lightning(t, strikes) {
  let v = 0;
  for (const { at, power = 1 } of strikes) {
    const d = t - at;
    if (d < 0 || d > 1.6) continue;
    const pulse = (c, w) => Math.exp(-(((d - c) / w) ** 2));
    v += power * (pulse(0.05, 0.05) + 0.55 * pulse(0.2, 0.04) + 0.85 * pulse(0.33, 0.07) + 0.3 * Math.exp(-d * 3.2));
  }
  return v;
}
