// Quick look: npm run still -- --t=3.2,12,20 [--scale=0.5] [--ep=...]
import { mkdirSync, writeFileSync } from 'node:fs';
import { serve, openStudio, arg, root } from './browser.mjs';
const s = await serve(), st = await openStudio(s.url, { ep: arg('ep', 'ep01-the-letter'), scale: +arg('scale', 0.5) });
mkdirSync(`${root}/out/stills`, { recursive: true });
for (const t of arg('t', '1').split(',').map(Number)) { const a = Date.now(), f = `${root}/out/stills/${t.toFixed(2).padStart(5, '0')}.jpg`; writeFileSync(f, await st.shot(t)); console.log(f, Date.now() - a, 'ms'); }
await st.browser.close(); await s.close(); process.exit(0);
