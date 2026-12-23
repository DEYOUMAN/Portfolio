import { clamp, smooth, lerp } from '../engine/math.js';
/** Mouth shapes: open, width (- rounded, + spread). M covers closed-lip sounds (p, b, m). */
export const SHAPES = { rest: [0.04, 0], M: [0, 0], A: [1.15, 0.1], E: [0.75, 0.3], I: [0.38, 0.6], O: [0.85, -0.9], U: [0.3, -1], S: [0.16, 0.4], N: [0.22, 0] };
/**
 * Lip-sync for one line. line = { at, end, visemes: [[secondsIntoLine, shape], ...] }.
 * Returns { k, open, width }; k is how much speech should override the acted mouth.
 */
export function speak(line, t) {
  const s = t - line.at, v = line.visemes, k = smooth(s / 0.12 + 0.6) * (1 - smooth((t - line.end) / 0.25));
  if (s < -0.1 || k <= 0) return { k: 0, open: 0, width: 0 };
  let i = 0; while (i < v.length - 1 && v[i + 1][0] <= s) i++;
  const cur = SHAPES[v[i][1]], prev = SHAPES[i ? v[i - 1][1] : 'rest'], e = smooth(clamp((s - v[i][0]) / 0.065));
  return { k, open: lerp(prev[0], cur[0], e), width: lerp(prev[1], cur[1], e) };
}
