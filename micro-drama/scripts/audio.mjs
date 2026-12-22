import { mkdirSync, writeFileSync } from 'node:fs';
import { wav } from '../src/audio/synth.js';
const root = new URL('..', import.meta.url).pathname, ep = (process.argv.find((a) => a.startsWith('--ep=')) || '--ep=ep01-the-letter').slice(5);
const { score } = await import(`../src/episodes/${ep}/score.js`);
mkdirSync(`${root}out`, { recursive: true }); writeFileSync(`${root}out/${ep}.wav`, wav(score(), 1.1)); console.log(`${root}out/${ep}.wav`);
