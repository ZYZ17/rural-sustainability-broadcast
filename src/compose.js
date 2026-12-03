// Browser-side broadcast composer for the offline snapshot mode.
//
// It mirrors backend/app/services/broadcast.py so a static deployment can build
// the same broadcast from a pre-generated snapshot instead of calling the API.
// The snapshot already contains Chinese number text for every price field, so
// this module never has to convert prices itself.

import { dateToZh, normalizeForSpeech, taipeiToday } from './speech.js';

export const BROADCAST_OPTION_KEYS = ['upper', 'middle', 'lower', 'avg', 'volume', 'trend'];

const FALLBACK_TEMPLATES = {
  intro: '各位鄉親大家好，今晡日係{date}。',
  trade_date: '行情日期：{date}。',
  weather_alert: '{text}。',
  weather_summary: '{text}',
  price: '{crop}，{market}{details}{trend}。',
  no_price: '{crop}，今晡日無行情。',
  outro: '以上係今晡日个行情，祝大家順心。',
};

export function normalizeOptions(value) {
  if (!Array.isArray(value)) return [...BROADCAST_OPTION_KEYS];
  const valid = new Set(BROADCAST_OPTION_KEYS);
  return [...new Set(value.filter((item) => valid.has(item)))];
}

function fillTemplate(template, values) {
  return String(template).replace(/\{(\w+)\}/g, (_, key) => (values[key] ?? ''));
}

function hasChange(row) {
  return row && row.change !== null && row.change !== undefined;
}

function compareCodes(a, b) {
  const left = String(a ?? '');
  const right = String(b ?? '');
  if (left < right) return -1;
  if (left > right) return 1;
  return 0;
}

function priceDetails(row, enabled) {
  const fields = row.fields || {};
  const details = [];
  if (enabled.includes('upper')) details.push(`上價${fields.upper ?? '無資料'}元`);
  if (enabled.includes('middle')) details.push(`中價${fields.middle ?? '無資料'}元`);
  if (enabled.includes('lower')) details.push(`下價${fields.lower ?? '無資料'}元`);
  if (enabled.includes('avg')) details.push(`平均價${fields.avg ?? '無資料'}元`);
  if (enabled.includes('volume')) details.push(`交易量${fields.volume ?? '無資料'}公斤`);
  return details;
}

export function composeBroadcast(snapshot, selection = {}, options = {}) {
  if (!snapshot) throw new Error('缺少離線快照資料');

  const cropIds = Array.isArray(selection.cropIds) ? selection.cropIds : [];
  const marketCodes = new Set(Array.isArray(selection.marketCodes) ? selection.marketCodes : []);
  const marketFilter = marketCodes.size ? marketCodes : null;
  const includeWeather = selection.includeWeather !== false;
  const enabled = normalizeOptions(selection.options);
  const today = options.today || taipeiToday();
  const calendar = snapshot.calendar?.[today] || {};
  const templates = { ...FALLBACK_TEMPLATES, ...(snapshot.templates || {}) };
  const crops = snapshot.crops || {};
  const rows = Array.isArray(snapshot.rows) ? snapshot.rows : [];

  const segments = [];

  let introText = fillTemplate(templates.intro, { date: dateToZh(today) });
  if (calendar.lunar_text) introText += calendar.lunar_text + '。';
  if (calendar.jieqi_text) introText += calendar.jieqi_text;
  segments.push({ type: 'intro', text: introText });

  const festival = calendar.festival;
  if (festival && Array.isArray(festival.greetings) && festival.greetings.length) {
    segments.push({
      type: 'festival',
      text: `${festival.name_zh}：${festival.greetings.join(' ')}`,
      data: {
        key: festival.key,
        name_zh: festival.name_zh,
        greetings: festival.greetings,
      },
    });
  }

  const tradeDate = snapshot.trade_date || today;
  if (tradeDate !== today) {
    const tradeDateText = snapshot.trade_date_text || dateToZh(tradeDate);
    segments.push({
      type: 'trade_date',
      text: fillTemplate(templates.trade_date, { date: tradeDateText }),
    });
  }

  if (includeWeather) {
    const alerts = snapshot.weather?.alerts || [];
    if (alerts.length) {
      for (const alert of alerts.slice(0, 2)) {
        segments.push({
          type: 'weather',
          kind: alert.kind,
          level: alert.level,
          text: fillTemplate(templates.weather_alert, { text: alert.text || '' }),
        });
      }
    } else {
      const summary = snapshot.weather?.summary || '目前無氣象資料。';
      segments.push({
        type: 'weather',
        text: fillTemplate(templates.weather_summary, { text: summary }),
      });
    }
  }

  for (const cropId of cropIds) {
    const crop = crops[cropId];
    if (!crop) continue;
    const cropRows = rows
      .filter((row) => row.crop_id === cropId && (!marketFilter || marketFilter.has(row.market_code)))
      .sort((a, b) => compareCodes(a.market_code, b.market_code));
    if (!cropRows.length) {
      segments.push({
        type: 'price',
        text: fillTemplate(templates.no_price, { crop: crop.name_hakka || crop.name_zh }),
        data: { crop_id: cropId, name_zh: crop.name_zh },
      });
      continue;
    }
    for (const row of cropRows) {
      const details = priceDetails(row, enabled);
      let trendText = '';
      if (enabled.includes('trend') && hasChange(row)) {
        trendText = '，比昨晡日' + (row.trend || '');
      }
      segments.push({
        type: 'price',
        text: fillTemplate(templates.price, {
          crop: crop.name_hakka || crop.name_zh,
          market: row.market_display || row.market_name || '',
          details: details.length ? '，' + details.join('，') : '',
          trend: trendText,
        }),
        data: row,
      });
    }
  }

  segments.push({ type: 'outro', text: templates.outro });

  for (const segment of segments) {
    segment.tts_text = normalizeForSpeech(segment.text);
  }

  const pausedParts = segments.map((segment, index) => {
    let text = String(segment.text).trim();
    if (index < segments.length - 1) {
      if (!/[。！？]$/.test(text)) text += '。';
      text += '，，，';
    }
    return text;
  });
  const fullText = pausedParts.join('');

  return {
    segments,
    full_text: fullText,
    tts_text: normalizeForSpeech(fullText),
    trade_date: tradeDate,
    options: enabled,
    lunar_date: calendar.lunar_text || '',
    solar_term: calendar.jieqi || '',
    festival: festival || null,
    generated_at: snapshot.generated_at || null,
    audio_url: null,
    weather_generated_at: snapshot.weather?.generated_at || null,
    weather_errors: snapshot.weather?.errors || [],
    offlined: true,
  };
}
