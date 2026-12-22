import { existsSync } from 'node:fs';
import path from 'node:path';
import puppeteer from 'puppeteer-core';
import { createServer } from 'vite';
export const root = path.resolve(import.meta.dirname, '..');
const candidates = [process.env.CHROME_PATH, '/opt/pw-browsers/chromium', '/usr/bin/google-chrome', '/usr/bin/chromium', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', 'C:/Program Files/Google/Chrome/Application/chrome.exe'];
export async function serve() { const s = await createServer({ root, logLevel: 'error', server: { port: 0, host: '127.0.0.1', hmr: false, watch: null } }); await s.listen(); return { url: `http://127.0.0.1:${s.httpServer.address().port}/`, close: () => s.close() }; }
export async function openStudio(url, { ep, scale = 1 }) {
  const executablePath = candidates.find((p) => p && existsSync(p)); if (!executablePath) throw new Error('Chrome not found: set CHROME_PATH');
  // GPU=1 uses the machine's graphics card; default is the software rasteriser
  const gl = process.env.GPU ? ['--enable-gpu', '--ignore-gpu-blocklist'] : ['--use-angle=swiftshader', '--enable-unsafe-swiftshader'];
  const browser = await puppeteer.launch({ executablePath, headless: true, protocolTimeout: 600000, args: ['--no-sandbox', '--disable-dev-shm-usage', ...gl] });
  const page = await browser.newPage(); page.on('pageerror', (e) => { console.error('[page]', e.message); process.exit(1); }); page.on('console', (m) => m.type() === 'error' && console.error('[page]', m.text()));
  await page.goto(`${url}?render&ep=${ep}&scale=${scale}`); await page.waitForFunction('window.studio', { timeout: 120000 });
  return { browser, page, meta: await page.evaluate('studio.meta'), shot: async (t, type, q) => Buffer.from((await page.evaluate((a, b, c) => studio.frame(a, b, c), t, type, q)).split(',')[1], 'base64') };
}
export const arg = (n, d) => { const a = process.argv.find((x) => x.startsWith(`--${n}=`)); return a ? a.split('=')[1] : d; };
