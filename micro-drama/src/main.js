// Browser entry. ?ep=<folder>&scale=0.5 ; the render script drives window.studio.
import { Stage } from './engine/stage.js';
const q = new URLSearchParams(location.search), id = q.get('ep') || 'ep01-the-letter', scale = +(q.get('scale') || (q.has('render') ? 1 : 0.4));
const episodes = import.meta.glob('./episodes/*/episode.js');
const mod = await episodes[`./episodes/${id}/episode.js`](), m = mod.meta;
const canvas = document.getElementById('c'), stage = new Stage(canvas, Math.round(m.width * scale), Math.round(m.height * scale));
const ep = await mod.create(stage);
window.studio = { meta: m, ep, frame(t, type = 'image/jpeg', quality = 0.97) { ep.render(t); return canvas.toDataURL(type, quality); } };
if (!q.has('render')) {
  const s = document.getElementById('scrub'), b = document.getElementById('play'), l = document.getElementById('time'); let on = false, last = 0, t = 0;
  const draw = () => { ep.render(t); l.textContent = t.toFixed(2); s.value = t / m.duration; };
  s.oninput = () => { t = s.value * m.duration; draw(); }; b.onclick = () => { on = !on; last = performance.now(); b.textContent = on ? 'Pause' : 'Play'; };
  const loop = (n) => { if (on) { t = (t + (n - last) / 1000) % m.duration; last = n; draw(); } requestAnimationFrame(loop); }; draw(); loop(0);
}
