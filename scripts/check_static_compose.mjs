// Verify that the browser composer and the FastAPI backend produce identical
// broadcasts, then check voice-pack coverage for every crop / market selection.
//
// Usage: node scripts/check_static_compose.mjs
//
// Requires data/snapshots/*.json (the same files used by build_static_data.py)
// and frontend/public/data/snapshot.json.

import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { composeBroadcast } from '../frontend/src/compose.js';
import { planSegments } from '../frontend/src/voicepack.js';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const readJson = (file) => JSON.parse(readFileSync(path.join(root, file), 'utf8'));

const snapshot = readJson('frontend/public/data/snapshot.json');
const bootstrap = readJson('frontend/public/data/bootstrap.json');

const cropIds = (bootstrap.crops || []).map((crop) => crop.id);
const marketCodes = (bootstrap.markets || []).map((market) => market.code);
const optionSets = [
  ['upper', 'middle', 'lower', 'avg', 'volume', 'trend'],
  ['upper', 'middle', 'lower'],
  ['avg', 'volume'],
  ['trend'],
  ['upper', 'trend'],
  [],
];

function buildCombos() {
  const combos = [];
  const seen = new Set();
  const add = (crop_ids, market_codes, options, include_weather = true) => {
    const key = JSON.stringify([crop_ids, market_codes, options, include_weather]);
    if (seen.has(key)) return;
    seen.add(key);
    combos.push({ crop_ids, market_codes, options, include_weather });
  };

  // Every crop / market pair, so parity covers the full selection matrix.
  for (const crop of cropIds) {
    for (const market of marketCodes) add([crop], [market], optionSets[0]);
  }
  for (const crop of cropIds.slice(0, 5)) {
    for (const options of optionSets) add([crop], marketCodes.slice(0, 2), options);
  }
  add(cropIds.slice(0, 2), marketCodes.slice(0, 3), optionSets[0], false);
  add([], [], optionSets[0]);
  return combos;
}

function runPython(args) {
  const candidates = ['python', 'py'];
  let lastError = null;
  for (const bin of candidates) {
    try {
      return execFileSync(bin, args, { cwd: root, encoding: 'utf8', maxBuffer: 64 * 1024 * 1024 });
    } catch (error) {
      lastError = error;
      if (error.code !== 'ENOENT') throw error;
    }
  }
  throw lastError;
}

function loadVoicePack() {
  const manifestPath = path.join(root, 'frontend/public/voice/manifest.json');
  if (!existsSync(manifestPath)) return null;
  const manifest = JSON.parse(readFileSync(manifestPath, 'utf8'));
  const keys = Object.keys(manifest.items || {});
  if (!keys.length) return null;
  return {
    ...manifest,
    keys: new Set(keys),
    maxKeyLength: keys.reduce((max, key) => Math.max(max, key.length), 1),
  };
}

function main() {
  const combos = buildCombos();
  const tempDir = mkdtempSync(path.join(tmpdir(), 'compose-check-'));
  const combosPath = path.join(tempDir, 'combos.json');
  writeFileSync(combosPath, JSON.stringify(combos), 'utf8');

  let expected;
  try {
    const stdout = runPython([
      '-X',
      'utf8',
      path.join(root, 'scripts/expected_broadcast.py'),
      combosPath,
      '--today',
      snapshot.built_for_date,
    ]);
    expected = JSON.parse(stdout);
  } finally {
    rmSync(tempDir, { recursive: true, force: true });
  }

  const diffs = [];
  for (let index = 0; index < combos.length; index += 1) {
    const combo = combos[index];
    const wanted = expected[index];
    const actual = composeBroadcast(
      snapshot,
      {
        cropIds: combo.crop_ids,
        marketCodes: combo.market_codes,
        includeWeather: combo.include_weather,
        options: combo.options,
      },
      { today: snapshot.built_for_date },
    );
    if (actual.segments.length !== wanted.segments.length) {
      diffs.push({ combo, reason: `segment count ${actual.segments.length} != ${wanted.segments.length}` });
      continue;
    }
    for (let i = 0; i < actual.segments.length; i += 1) {
      if (actual.segments[i].tts_text !== wanted.segments[i].tts_text) {
        diffs.push({
          combo,
          segment: i,
          expected: wanted.segments[i].tts_text,
          actual: actual.segments[i].tts_text,
        });
        break;
      }
    }
    if (actual.full_text !== wanted.full_text) {
      diffs.push({ combo, reason: 'full_text differs' });
    }
  }

  console.log(`parity      : ${combos.length - diffs.length}/${combos.length} selections match the backend`);
  for (const diff of diffs.slice(0, 5)) console.log('  diff:', JSON.stringify(diff));

  const pack = loadVoicePack();
  if (!pack) {
    console.log('voicepack   : manifest not found, skipped coverage check');
  } else {
    let ok = 0;
    let worstCoverage = 1;
    const failures = [];
    let checked = 0;
    for (const crop of cropIds) {
      for (const market of marketCodes) {
        checked += 1;
        const broadcast = composeBroadcast(
          snapshot,
          { cropIds: [crop], marketCodes: [market], includeWeather: true, options: optionSets[0] },
          { today: snapshot.built_for_date },
        );
        const plan = planSegments(broadcast.segments, pack, { gapMs: 1000, threshold: 0.9 });
        worstCoverage = Math.min(worstCoverage, plan.coverage);
        if (plan.ok) ok += 1;
        else failures.push({ crop, market, coverage: plan.coverage, missing: plan.missing.slice(0, 5) });
      }
    }
    console.log(`voicepack   : ${ok}/${checked} selections covered, worst coverage ${(worstCoverage * 100).toFixed(1)}%`);
    for (const failure of failures.slice(0, 5)) console.log('  missing:', JSON.stringify(failure));
  }

  if (diffs.length) {
    console.error('FAILED: offline composer differs from the backend.');
    process.exitCode = 1;
  }
}

main();
