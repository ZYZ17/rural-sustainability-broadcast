// Pre-rendered voice pack player.
//
// The pack contains short phrases and number fragments.  Broadcast sentences
// are planned into a sequence of clips and pauses, then scheduled with Web
// Audio so playback has no HTMLAudioElement gaps.  If any part of a sentence is
// missing, the caller can fall back to the live TTS job API.

const DIGITS = '零一二三四五六七八九';
const PUNCTUATION = new Set('，。！？、；：…「」『』【】〔〕（）()[]{}!?,.;: \t\r\n');
const PAUSE_MS = {
  '，': 350,
  '。': 700,
  '！': 700,
  '？': 700,
  '、': 300,
  '；': 350,
  '：': 350,
  '…': 500,
};

function numToZhInt(value) {
  const number = Math.round(Number(value));
  if (!Number.isFinite(number)) return '';
  if (number === 0) return '零';
  if (number < 0) return '負' + numToZhInt(-number);
  const text = String(number);
  const length = text.length;
  let output = '';
  let zeroPending = false;
  for (let index = 0; index < length; index += 1) {
    const digit = Number(text[index]);
    const position = length - index - 1;
    if (digit === 0) {
      zeroPending = true;
      if (position === 4) output += '萬';
      continue;
    }
    if (zeroPending && output) output += '零';
    zeroPending = false;
    output += DIGITS[digit];
    if (position % 4 === 3) output += '千';
    else if (position % 4 === 2) output += '百';
    else if (position % 4 === 1) output += '十';
    if (position === 4) output += '萬';
  }
  if (output.startsWith('一十')) output = output.slice(1);
  return output;
}

function numToZh(value) {
  const number = Number(value);
  if (!Number.isFinite(number)) return '';
  if (Number.isInteger(number)) return numToZhInt(number);
  const absolute = Math.abs(number);
  const whole = Math.floor(absolute);
  const fraction = String(absolute).split('.')[1] || '';
  return (number < 0 ? '負' : '') + numToZhInt(whole) + '點' + [...fraction].map((digit) => DIGITS[Number(digit)]).join('');
}

export function normalizeForSpeech(text) {
  let result = String(text || '');
  result = result.replace(/[０-９]/g, (char) => String.fromCharCode(char.charCodeAt(0) - 0xfee0));
  result = result.replace(/(\d),(\d)/g, '$1$2');
  result = result.replace(/(\d+(?:\.\d+)?)\s*%/g, (_, number) => '百分之' + numToZh(Number(number)));
  result = result.replace(/(\d)\s*(?:~|～|-)\s*(\d)/g, '$1到$2');
  result = result.replace(/\d+(?:\.\d+)?/g, (match) => numToZh(Number(match)));
  result = result.replace(/、/g, '，').replace(/；/g, '，').replace(/：/g, '，').replace(/…/g, '。');
  result = result.replace(/[「」『』【】〔〕（）()\[\]{}]/g, '');
  result = result.replace(/[ \t]+/g, ' ');
  result = result.replace(/\s+([，。！？])/g, '$1').replace(/([，。！？])\s+/g, '$1');
  result = result.replace(/。{2,}/g, '。');
  return result.trim();
}

export async function loadVoicePack(manifestUrl, fetchImpl = fetch) {
  const response = await fetchImpl(manifestUrl, { cache: 'no-store' });
  if (!response.ok) throw new Error(`voice manifest HTTP ${response.status}`);
  const payload = await response.json();
  const items = payload?.items || {};
  const keys = Object.keys(items);
  if (!keys.length) throw new Error('voice manifest is empty');
  const maxKeyLength = keys.reduce((max, key) => Math.max(max, key.length), 1);
  return {
    ...payload,
    items,
    keys: new Set(keys),
    maxKeyLength,
  };
}

function longestMatch(text, keys, maxKeyLength, index) {
  const limit = Math.min(maxKeyLength, text.length - index);
  for (let length = limit; length > 0; length -= 1) {
    const candidate = text.slice(index, index + length);
    if (keys.has(candidate)) return candidate;
  }
  return null;
}

function pushPause(items, ms) {
  if (ms <= 0) return;
  const last = items[items.length - 1];
  if (last?.type === 'pause') {
    last.ms = Math.max(last.ms, ms);
    return;
  }
  items.push({ type: 'pause', ms });
}

export function planText(text, pack, options = {}) {
  const normalized = normalizeForSpeech(text);
  const keys = pack.keys;
  const maxKeyLength = pack.maxKeyLength;
  const items = [];
  const missing = [];
  let matchedChars = 0;
  let totalChars = 0;
  let index = 0;

  while (index < normalized.length) {
    const char = normalized[index];
    if (PUNCTUATION.has(char)) {
      pushPause(items, PAUSE_MS[char] || 0);
      index += 1;
      continue;
    }
    const match = longestMatch(normalized, keys, maxKeyLength, index);
    if (match) {
      const entry = pack.items[match];
      if (entry?.file) {
        items.push({ type: 'clip', key: match, file: entry.file, duration: Number(entry.duration) || 0 });
        matchedChars += match.length;
      } else {
        missing.push(match);
      }
      totalChars += match.length;
      index += match.length;
      continue;
    }
    const start = index;
    index += 1;
    while (index < normalized.length) {
      if (PUNCTUATION.has(normalized[index])) break;
      if (longestMatch(normalized, keys, maxKeyLength, index)) break;
      index += 1;
    }
    const chunk = normalized.slice(start, index);
    if (chunk) {
      missing.push(chunk);
      totalChars += chunk.length;
    }
  }

  const coverage = totalChars ? matchedChars / totalChars : 1;
  const durationMs = items.reduce((sum, item) => {
    if (item.type === 'pause') return sum + item.ms;
    return sum + (item.duration || item.key.length * 0.22) * 1000;
  }, 0);
  return {
    items,
    missing,
    coverage,
    durationMs,
    ok: coverage >= (options.threshold ?? 0.9) && missing.length === 0,
  };
}

export function planSegments(segments, pack, options = {}) {
  const gapMs = options.gapMs ?? 1000;
  const items = [];
  (segments || []).forEach((segment, index) => {
    const text = segment.tts_text || segment.text || '';
    const plan = planText(text, pack, options);
    items.push(...plan.items);
    if (index < segments.length - 1) pushPause(items, gapMs);
  });
  // Recompute coverage from the concatenated text so numbers do not skew it.
  const fullText = (segments || []).map((segment) => segment.tts_text || segment.text || '').join('，');
  const overall = planText(fullText, pack, options);
  const durationMs = items.reduce((sum, item) => {
    if (item.type === 'pause') return sum + item.ms;
    return sum + (item.duration || item.key.length * 0.22) * 1000;
  }, 0);
  return {
    items,
    missing: overall.missing,
    coverage: overall.coverage,
    durationMs,
    ok: overall.ok,
  };
}

export function createVoicePackPlayer() {
  let context = null;
  let buffers = new Map();
  let sources = [];
  let token = 0;
  let endTimer = null;
  let remainingMs = 0;
  let timerStartedAt = 0;
  let onEnded = null;
  let playing = false;
  let paused = false;

  function scheduleEndTimer(ms, myToken) {
    clearTimeout(endTimer);
    remainingMs = Math.max(0, ms);
    timerStartedAt = performance.now();
    endTimer = setTimeout(() => {
      if (playing) finish(myToken);
    }, remainingMs);
  }

  function ensureContext() {
    if (!context) {
      const Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) throw new Error('此瀏覽器不支援 Web Audio');
      context = new Ctx();
    }
    return context;
  }

  function unlock() {
    try {
      const ctx = ensureContext();
      if (ctx.state === 'suspended') ctx.resume().catch(() => {});
    } catch (_) {
      // 不支援 Web Audio 時由 play() 回報並退回即時合成。
    }
  }

  async function loadBuffer(file, resolveUrl) {
    if (buffers.has(file)) return buffers.get(file);
    const response = await fetch(resolveUrl(file), { cache: 'force-cache' });
    if (!response.ok) throw new Error(`voice clip HTTP ${response.status}`);
    const arrayBuffer = await response.arrayBuffer();
    const buffer = await context.decodeAudioData(arrayBuffer);
    buffers.set(file, buffer);
    return buffer;
  }

  function clearSources() {
    for (const source of sources) {
      try {
        source.onended = null;
        source.stop();
      } catch (_) {
        // already stopped
      }
    }
    sources = [];
  }

  function finish(myToken) {
    if (myToken !== token) return;
    playing = false;
    paused = false;
    clearTimeout(endTimer);
    endTimer = null;
    clearSources();
    const callback = onEnded;
    onEnded = null;
    if (callback) callback();
  }

  async function play(plan, options = {}) {
    stop();
    const myToken = token + 1;
    token = myToken;
    onEnded = options.onEnded || null;
    const ctx = ensureContext();
    await ctx.resume();
    if (ctx.state !== 'running') throw new Error('瀏覽器阻擋了語音播放');

    const resolveUrl = options.resolveUrl || ((file) => file);
    const files = [...new Set(plan.items.filter((item) => item.type === 'clip').map((item) => item.file))];
    await Promise.all(files.map((file) => loadBuffer(file, resolveUrl)));
    if (myToken !== token) return;

    playing = true;
    paused = false;
    let when = ctx.currentTime + 0.06;
    let lastSource = null;
    for (const item of plan.items) {
      if (myToken !== token) return;
      if (item.type === 'pause') {
        when += item.ms / 1000;
        continue;
      }
      const buffer = buffers.get(item.file);
      if (!buffer) continue;
      const source = ctx.createBufferSource();
      source.buffer = buffer;
      source.connect(ctx.destination);
      source.start(when);
      when += buffer.duration;
      sources.push(source);
      lastSource = source;
    }
    if (lastSource) {
      lastSource.onended = () => finish(myToken);
    } else {
      finish(myToken);
      return;
    }
    // Fallback in case onended is missed after tab suspension.
    const totalMs = Math.max(0, (when - ctx.currentTime) * 1000) + 400;
    scheduleEndTimer(totalMs, myToken);
  }

  function pause() {
    if (!context || !playing || paused) return;
    paused = true;
    remainingMs = Math.max(0, remainingMs - (performance.now() - timerStartedAt));
    clearTimeout(endTimer);
    endTimer = null;
    context.suspend().catch(() => {});
  }

  function resume() {
    if (!context || !paused) return;
    paused = false;
    const myToken = token;
    scheduleEndTimer(remainingMs, myToken);
    context.resume().catch(() => {});
  }

  function stop() {
    token += 1;
    playing = false;
    paused = false;
    onEnded = null;
    clearTimeout(endTimer);
    endTimer = null;
    clearSources();
    if (context?.state === 'suspended') context.resume().catch(() => {});
  }

  return {
    unlock,
    play,
    pause,
    resume,
    stop,
    isPlaying: () => playing && !paused,
    isPaused: () => playing && paused,
    isActive: () => playing,
  };
}
