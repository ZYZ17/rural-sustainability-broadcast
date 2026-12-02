import { existsSync, readFileSync, statSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { planSegments } from '../frontend/src/voicepack.js';

const manifestPath = resolve(process.argv[2] || 'frontend/public/voice/manifest.json');
const broadcastPath = resolve(process.argv[3] || 'frontend/public/data/broadcast.json');
// Clips live next to the manifest: voice/manifest.json -> voice/clips/*.wav
const publicDir = resolve(dirname(manifestPath), '..');

const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
const broadcast = JSON.parse(readFileSync(broadcastPath, 'utf8'));
const keys = Object.keys(manifest.items || {});
const pack = {
  ...manifest,
  keys: new Set(keys),
  maxKeyLength: keys.reduce((max, key) => Math.max(max, key.length), 1),
};

const plan = planSegments(broadcast.segments || [], pack, { gapMs: 1000, threshold: 0.9 });
const clipItems = plan.items.filter((item) => item.type === 'clip');
const files = [...new Set(clipItems.map((item) => item.file))];
const missingFiles = files.filter((file) => !existsSync(resolve(publicDir, file)));
const bytes = files.reduce((sum, file) => {
  const path = resolve(publicDir, file);
  return sum + (existsSync(path) ? statSync(path).size : 0);
}, 0);

console.log(
  `manifest=${keys.length} clips=${clipItems.length} unique=${files.length} ` +
    `coverage=${(plan.coverage * 100).toFixed(1)}% duration=${(plan.durationMs / 1000).toFixed(1)}s ` +
    `download=${(bytes / 1024 / 1024).toFixed(2)}MB`,
);
if (plan.missing.length) {
  console.log('missing:');
  for (const chunk of plan.missing) console.log(`  ${chunk}`);
}
if (missingFiles.length) {
  console.log('missing files:');
  for (const file of missingFiles) console.log(`  ${file}`);
}
process.exitCode = plan.ok && !missingFiles.length ? 0 : 1;
