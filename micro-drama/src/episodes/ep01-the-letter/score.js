import { existsSync, readFileSync } from 'node:fs';
import { Track, readWav, make, whiteNoise, filter, env, pluck, pad, boom, thunder, knock, rain, reverb } from '../../audio/synth.js';
import { ramp, window4 } from '../../engine/math.js';
import { CUES as C } from './cues.js';

/** Music and sound design for "The Letter", in D minor. Returns the final mix. */
export function score() {
  const D = C.duration, music = new Track(D), fx = new Track(D), out = new Track(D);

  // ---- music
  const chord = (at, sec, notes, g, o = {}) => notes.forEach((n, i) => music.add(pad(n, sec, { seed: n + at, ...o }), at, g, (i / (notes.length - 1 || 1) - 0.5) * 1.1));
  chord(0, 3.3, [38, 50, 57], 0.1, { attack: 0.8, release: 0.3, cutoff: 500 });
  // the sting: low hit, brass-like cluster, high shimmer
  music.add(boom(95, 36, 2.8, 1.7), C.sting, 0.95);
  chord(C.sting, 2.3, [38, 45, 50, 53, 56, 62], 0.23, { attack: 0.03, release: 1.7, cutoff: 2300 });
  chord(C.sting, 1.9, [80, 81], 0.05, { attack: 0.02, release: 1.5, cutoff: 5000, trem: 0.7 });
  // reading: sparse kora figure over a held fifth
  chord(5, 6.2, [38, 45, 53], 0.085, { attack: 1.6, cutoff: 620 });
  [[5.2, 62], [5.9, 65], [6.6, 69], [7.6, 68], [8.4, 65], [9.2, 62], [9.9, 57], [10.4, 58]].forEach(([t, n], i) => music.add(pluck(n, 3, i + 7, 0.45), t, 0.42, i % 2 ? 0.3 : -0.3));
  // the news lands
  music.add(boom(70, 34, 2.4, 2), C.shock, 0.5);
  chord(C.shock, 4.6, [34, 46, 53, 57, 62], 0.115, { attack: 0.5, cutoff: 900 });
  chord(11.6, 4, [74, 75], 0.026, { attack: 2.4, cutoff: 3000, trem: 0.8 });
  // tears: Bb - Gm - A
  chord(15, 3.6, [38, 50, 57, 62, 65], 0.115, { cutoff: 1000 }); chord(18.2, 3.7, [34, 46, 53, 62, 65], 0.14, { cutoff: 1200 }); chord(21.5, 2.5, [31, 43, 55, 58, 62], 0.15, { cutoff: 1300 }); chord(23.4, 2.0, [33, 45, 57, 61, 64], 0.15, { cutoff: 1300, release: 0.35 });
  [[15.4, 69], [16.2, 65], [17.6, 62], [18.4, 74], [19.1, 72], [19.8, 70], [20.6, 69], [21.6, 70], [22.4, 67], [23.2, 62], [24.0, 64], [24.6, 61]].forEach(([t, n], i) => music.add(pluck(n, 3.2, i + 40, 0.38), t, 0.4, i % 2 ? 0.35 : -0.25));
  // cliffhanger: heartbeat and riser into the cut
  for (const t of [25.9, 26.12, 26.65, 26.87, 27.45, 27.62]) music.add(boom(62, 42, 0.4, 13), t, 0.75);
  chord(25.5, C.black - 25.5, [37, 38, 49, 50], 0.12, { attack: 1.8, release: 0.03, cutoff: 1400, trem: 0.6 });
  const rs = C.black - 26; music.add(env(filter(whiteNoise(rs, 90), 'band', (t) => 350 * 14 ** (t / rs), 1.2), (t) => (t / rs) ** 2.4 * Math.min(1, (rs - t) * 60)), 26, 0.55);
  music.add(boom(80, 30, 2.1, 1.6), C.black, 1.0);
  music.add(pluck(50, 1.8, 91, 0.4), C.title, 0.55); music.add(pluck(56, 1.7, 92, 0.4), C.title + 0.18, 0.42, 0.3);

  // ---- effects
  for (const s of C.lightning) fx.add(thunder(Math.round(s.at * 10), 5.5, s.power), s.at + (s.power < 0.8 ? 0.7 : 0.28), s.power < 0.8 ? 0.35 : 0.95, 0.25);
  C.steps.forEach((t, i) => fx.add(make(0.14, (x) => (Math.sin(6.283 * (150 - i % 2 * 18) * x) * Math.exp(-x * 45) + 0.25 * Math.sin(6.283 * 1900 * x) * Math.exp(-x * 160))), t, 0.17, -0.45 + i * 0.07));
  fx.add(env(filter(whiteNoise(0.6, 12), 'band', (t) => 700 + 250 * Math.sin(t * 9), 9), (t) => Math.sin(Math.PI * t / 0.6) * (0.5 + 0.5 * Math.sin(t * 130))), 0.05, 0.6, -0.5); // hinge
  fx.add(knock(13, 0.6), C.doorShut, 0.55, -0.5); fx.add(knock(14, 0.4), C.doorShut + 0.05, 0.3, -0.5);
  fx.add(make(0.4, (x) => Math.sin(6.283 * 78 * x) * Math.exp(-x * 20)), C.bagLand, 0.7, -0.35); fx.add(env(filter(whiteNoise(0.3, 15), 'low', 1300), (t) => Math.exp(-t * 24)), C.bagLand, 0.65, -0.35);
  const paper = (at, sec, g, seed) => fx.add(env(filter(whiteNoise(sec, seed), 'high', 2600), (t) => Math.sin(Math.PI * t / sec) * Math.max(0, Math.sin(t * 47 + Math.sin(t * 91) * 2)) ** 2), at, g, 0.1);
  paper(C.grab, 0.35, 0.1, 20); paper(C.flap, 0.6, 0.17, 21); paper(C.pull, 0.6, 0.13, 22); paper(C.unfold, 0.7, 0.17, 23);
  for (let i = 0; i < 26; i++) paper(C.shock + 0.6 + i * 0.16, 0.11, 0.045, 30 + i); // trembling sheet
  const breath = (at, sec, g, f, seed) => fx.add(env(filter(whiteNoise(sec, seed), 'band', (t) => f * (1 + 0.5 * t / sec), 1.6), (t) => Math.sin(Math.PI * (t / sec) ** 0.6)), at, g);
  breath(C.seesEnvelope + 0.05, 0.32, 0.22, 1500, 70); breath(C.shock + 0.25, 0.5, 0.26, 1300, 71); breath(16.7, 0.45, 0.2, 1400, 72);
  for (const [i, t] of [19.4, 20.7, 22.6, 23.9].entries()) { breath(t, 0.16, 0.17, 1500, 75 + i); breath(t + 0.22, 0.2, 0.17, 1600, 80 + i); breath(t + 0.55, 0.6, 0.11, 900, 85 + i); }
  breath(25.45, 0.3, 0.27, 1600, 95);
  C.knocks.forEach((t, i) => fx.add(knock(50 + i), t, i < 3 ? 0.95 : 1.2, -0.45));

  // ---- mix: sound of the storm ducks for the hits, and dies on the cut
  const voice = new Track(D), duck = (t) => 1 - 0.55 * Math.max(...C.lines.map((l) => window4(t, l.at - 0.25, l.at, l.end, l.end + 0.5)));
  for (const l of C.lines) { // recordings are private and not in git: without them the line is simply silent
    const f = new URL(`../../../${l.file}`, import.meta.url);
    if (existsSync(f)) voice.add(readWav(readFileSync(f)), l.at, 0.85); else console.warn(`missing dialogue: ${l.file}`);
  }
  const bed = new Track(D), room = rain(D, 300);
  bed.mix(music, 0.85).mix(reverb(music, { size: 0.86 }), 0.75).mix(fx, 0.9).mix(reverb(fx, { size: 0.76, damp: 0.45 }), 0.5);
  bed.mix(room, (t) => 0.62 * (1 + 0.5 * (1 - ramp(t, 1.2, 2))) * (1 - 0.35 * window4(t, C.sting, C.sting + 0.1, 4, 5)) * (1 - 0.6 * ramp(t, 25.1, 25.35)) * (1 - 0.65 * ramp(t, C.black, C.black + 0.06)));
  out.mix(bed, duck).mix(voice).mix(reverb(voice, { size: 0.7, damp: 0.5 }), 0.22);
  for (const c of [out.L, out.R]) for (let i = 0; i < c.length; i++) c[i] *= Math.min(1, i / 1500, (c.length - i) / 14000);
  return out;
}
