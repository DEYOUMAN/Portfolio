// Full episode: node scripts/render.mjs [--ep=..] [--workers=4] [--scale=1] [--from=0 --to=30] [--resume] [--name=output-name]
import { execFileSync } from 'node:child_process';
import { existsSync, mkdirSync, renameSync, rmSync, writeFileSync } from 'node:fs';
import { serve, openStudio, arg, root } from './browser.mjs';
const ep = arg('ep', 'ep01-the-letter'), scale = +arg('scale', 1), workers = +arg('workers', 4), resume = process.argv.includes('--resume');
const dir = `${root}/out/frames/${ep}`, t0 = Date.now(), secs = () => ((Date.now() - t0) / 1000).toFixed(1);
if (!resume) rmSync(dir, { recursive: true, force: true }); mkdirSync(dir, { recursive: true });
const s = await serve(), first = await openStudio(s.url, { ep, scale }), { fps, duration, title } = first.meta;
const a = Math.round(+arg('from', 0) * fps), b = Math.round(+arg('to', duration) * fps), file = (i) => `${dir}/${String(i - a).padStart(5, '0')}.jpg`;
const todo = []; for (let i = a; i < b; i++) if (!resume || !existsSync(file(i))) todo.push(i);
const total = todo.length; let done = 0;
const run = async (st) => { for (let i; (i = todo.shift()) !== undefined;) { const buf = await st.shot(i / fps); writeFileSync(`${file(i)}.part`, buf); renameSync(`${file(i)}.part`, file(i)); if (++done % 60 === 0) console.log(`${done}/${total} frames, ${secs()}s`); } await st.browser.close(); };
await Promise.all([run(first), ...Array.from({ length: workers - 1 }, () => openStudio(s.url, { ep, scale }).then(run))]);
await s.close(); console.log(`frames: ${secs()}s`);
execFileSync('node', [`${root}/scripts/audio.mjs`, `--ep=${ep}`], { stdio: 'inherit' }); console.log(`audio: ${secs()}s`);
const out = `${root}/out/${arg('name', ep)}${scale === 1 ? '' : '-preview'}.mp4`;
execFileSync('ffmpeg', ['-v', 'error', '-y', '-framerate', `${fps}`, '-i', `${dir}/%05d.jpg`, '-ss', `${a / fps}`, '-t', `${(b - a) / fps}`, '-i', `${root}/out/${ep}.wav`,
  '-vf', 'scale=out_color_matrix=bt709:out_range=tv,format=yuv420p', '-c:v', 'libx264', '-preset', 'slow', '-crf', '21', '-maxrate', '12M', '-bufsize', '24M', '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709', '-c:a', 'aac', '-b:a', '192k', '-af', 'volume=1dB,alimiter=limit=0.84:level=false,aresample=48000', '-movflags', '+faststart', '-metadata', `title=${title}`, out], { stdio: 'inherit' });
console.log(`DONE ${out}\ntotal render time: ${secs()}s for ${total} frames, ${workers} workers`); process.exit(0);
