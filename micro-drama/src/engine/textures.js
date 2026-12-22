import * as THREE from 'three';
import { rng } from './math.js';

export function canvasTexture(w, h, draw, { repeat = null, srgb = true } = {}) {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  draw(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  if (repeat) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(...repeat); }
  return t;
}

/** West African wax-print cloth: concentric medallions, petals and dots. Tileable. */
export function waxPrint({ ground = '#1d2f6f', a = '#f2701d', b = '#ffd35c', c = '#fff3dc' } = {}, repeat = [1, 1]) {
  return canvasTexture(512, 512, (g, S) => {
    g.fillStyle = ground; g.fillRect(0, 0, S, S);
    const disc = (x, y, r, f) => { g.fillStyle = f; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); };
    const medal = (x, y, k) => {
      disc(x, y, 118 * k, c); disc(x, y, 109 * k, a); disc(x, y, 84 * k, ground);
      for (let i = 0; i < 12; i++) {
        const t = (i / 12) * Math.PI * 2;
        g.save(); g.translate(x + Math.cos(t) * 62 * k, y + Math.sin(t) * 62 * k); g.rotate(t);
        g.fillStyle = b; g.beginPath(); g.ellipse(0, 0, 19 * k, 9 * k, 0, 0, 7); g.fill(); g.restore();
        disc(x + Math.cos(t + 0.26) * 97 * k, y + Math.sin(t + 0.26) * 97 * k, 6 * k, c);
      }
      disc(x, y, 36 * k, c); disc(x, y, 28 * k, a); disc(x, y, 12 * k, b);
    };
    medal(S / 2, S / 2, 1.25);
    for (const x of [0, S]) for (const y of [0, S]) medal(x, y, 0.95);
    for (const [x, y] of [[S / 2, 0], [S / 2, S], [0, S / 2], [S, S / 2]]) { disc(x, y, 40, b); disc(x, y, 28, ground); disc(x, y, 13, c); }
  }, { repeat });
}

export const woodTexture = (base = '#7a4526', dark = '#4c2814', repeat = [1, 1]) => canvasTexture(512, 512, (g, S) => {
  const r = rng(4);
  g.fillStyle = base; g.fillRect(0, 0, S, S);
  g.strokeStyle = dark;
  for (let i = 0; i < 70; i++) {
    const y = r() * S; g.globalAlpha = 0.08 + r() * 0.2; g.lineWidth = 1 + r() * 3;
    g.beginPath(); g.moveTo(0, y); g.bezierCurveTo(S * 0.3, y + r() * 16 - 8, S * 0.7, y + r() * 16 - 8, S, y); g.stroke();
  }
}, { repeat });

export const tileTexture = (repeat) => canvasTexture(512, 512, (g, S) => {
  const r = rng(9), n = 4, s = S / n;
  g.fillStyle = '#5b3a2c'; g.fillRect(0, 0, S, S);
  for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
    const l = 38 + r() * 6;
    g.fillStyle = `hsl(${17 + r() * 5} 42% ${l}%)`; g.fillRect(i * s + 2, j * s + 2, s - 4, s - 4);
  }
}, { repeat });

export const rugTexture = () => canvasTexture(1024, 1024, (g, S) => {
  const ring = (r, f) => { g.fillStyle = f; g.beginPath(); g.arc(S / 2, S / 2, r, 0, 7); g.fill(); };
  ring(512, '#d8a86a'); ring(480, '#8c2f22'); ring(425, '#e9c88e'); ring(405, '#1f4a55'); ring(300, '#e9c88e'); ring(285, '#b4502a'); ring(120, '#e9c88e'); ring(95, '#1f4a55');
  for (let i = 0; i < 32; i++) {
    const t = (i / 32) * Math.PI * 2; g.save(); g.translate(S / 2, S / 2); g.rotate(t);
    g.fillStyle = '#e9c88e'; g.beginPath(); g.moveTo(325, 0); g.lineTo(355, 17); g.lineTo(385, 0); g.lineTo(355, -17); g.fill();
    g.fillStyle = i % 2 ? '#1f4a55' : '#e9c88e'; g.beginPath(); g.moveTo(160, 0); g.lineTo(215, 13); g.lineTo(262, 0); g.lineTo(215, -13); g.fill();
    g.restore();
  }
});

export const letterTexture = (ink = 1) => canvasTexture(512, 700, (g, W, H) => {
  const r = rng(21);
  g.fillStyle = '#f7ecd2'; g.fillRect(0, 0, W, H);
  g.strokeStyle = '#26315e'; g.globalAlpha = ink; g.lineWidth = 3.4; g.lineCap = 'round';
  for (let line = 0; line < 13; line++) {
    let x = 56 + (line === 0 ? 0 : r() * 8); const y = 84 + line * 44;
    const end = line === 0 ? 220 : line === 12 ? 300 : 400 + r() * 60;
    while (x < end) {
      const len = 24 + r() * 60; g.beginPath(); g.moveTo(x, y);
      for (let q = 0; q < len; q += 6) g.quadraticCurveTo(x + q + 3, y - 5 - r() * (r() > 0.75 ? 24 : 12), x + q + 6, y + (r() > 0.9 ? 9 : 0));
      g.stroke(); x += len + 15;
    }
  }
});

/** Abidjan's Plateau at night over the lagoon. Alpha = sky mask (for lightning). */
export const abidjanTexture = () => {
  const W = 1400, H = 1100, horizon = 730;
  const c = document.createElement('canvas'); c.width = W; c.height = H;
  const g = c.getContext('2d'), r = rng(77);
  const sky = g.createLinearGradient(0, 0, 0, horizon);
  sky.addColorStop(0, '#0b1230'); sky.addColorStop(0.6, '#1f2450'); sky.addColorStop(1, '#4a3558');
  g.fillStyle = sky; g.fillRect(0, 0, W, H);
  for (let i = 0; i < 40; i++) { // clouds
    const x = r() * W, y = r() * 420, s = 80 + r() * 190, gr = g.createRadialGradient(x, y, 0, x, y, s);
    gr.addColorStop(0, 'rgba(75,80,125,.22)'); gr.addColorStop(1, 'rgba(75,80,125,0)');
    g.fillStyle = gr; g.fillRect(0, 0, W, horizon);
  }
  const lights = ['#ffc56b', '#ffe0a0', '#ff9d4a', '#9fd8ff', '#ffd98a'];
  const tower = (x, w, h, fill, p = 0.45) => {
    g.fillStyle = fill; g.fillRect(x, horizon - h, w, h);
    for (let a = x + 6; a < x + w - 8; a += 13) for (let b = horizon - h + 9; b < horizon - 8; b += 16)
      if (r() < p) { g.fillStyle = lights[(r() * 5) | 0]; g.globalAlpha = 0.45 + r() * 0.55; g.fillRect(a, b, 7, 8); g.globalAlpha = 1; }
  };
  for (let x = -20; x < W; x += 34 + r() * 40) tower(x, 40 + r() * 50, 60 + r() * 150, '#171b3b', 0.32);
  for (const [x, w, h] of [[120, 95, 300], [250, 70, 230], [420, 88, 390], [530, 75, 320], [880, 92, 350], [1010, 72, 265], [1190, 100, 330]]) tower(x, w, h, '#10142d', 0.5);
  // La Pyramide
  g.fillStyle = '#0e1228'; g.beginPath(); g.moveTo(640, horizon); g.lineTo(735, horizon - 270); g.lineTo(765, horizon - 270); g.lineTo(860, horizon); g.fill();
  for (let b = 0; b < 14; b++) { const y = horizon - 14 - b * 18, half = 98 - b * 5.6; g.fillStyle = '#ffbe66'; for (let a = -half + 10; a < half - 10; a += 13) if (r() < 0.45) g.fillRect(750 + a, y, 7, 7); }
  for (const x of [464, 926]) { g.fillStyle = '#ff4a3a'; g.beginPath(); g.arc(x, x === 464 ? 330 : 370, 6, 0, 7); g.fill(); }
  // lagoon with reflections, and the bridge
  const lag = g.createLinearGradient(0, horizon, 0, H); lag.addColorStop(0, '#1a1d3f'); lag.addColorStop(1, '#080b1c');
  g.fillStyle = lag; g.fillRect(0, horizon, W, H - horizon);
  for (let i = 0; i < 190; i++) { const x = r() * W, l = 30 + r() * 190; g.globalAlpha = 0.1 + r() * 0.3; g.fillStyle = lights[(r() * 5) | 0]; for (let y = horizon + 4; y < horizon + l; y += 9) g.fillRect(x + r() * 8 - 4, y, 8 + r() * 10, 3); }
  g.globalAlpha = 1; g.fillStyle = '#0a0d20'; g.fillRect(0, horizon + 34, W, 13);
  for (let x = 20; x < W; x += 62) { g.fillStyle = '#ffd08a'; g.beginPath(); g.arc(x, horizon + 20, 6, 0, 7); g.fill(); g.fillStyle = '#0a0d20'; g.fillRect(x - 1, horizon + 24, 3, 14); }
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; return t;
};
