// Shared speech/text helpers.
//
// These rules must stay in sync with backend/app/services/textnorm.py so the
// browser-composed broadcast (offline snapshot mode) produces exactly the same
// tts_text as the FastAPI backend.

const DIGITS = '零一二三四五六七八九';
const WEEKDAYS = '日一二三四五六';

export function numToZhInt(value) {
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

export function numToZh(value) {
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
  result = result.replace(/(\d),(?=\d)/g, '$1');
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

export function dateToZh(isoDate) {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(isoDate || ''));
  if (!match) return String(isoDate || '');
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const weekday = WEEKDAYS[new Date(Date.UTC(year, month - 1, day)).getUTCDay()];
  return `${numToZhInt(month)}月${numToZhInt(day)}號，拜${weekday}`;
}

// Taiwan is UTC+8 all year. The backend keys dates on Asia/Taipei, so the
// browser must do the same even when the visitor's clock is in another zone.
export function taipeiToday(now = Date.now()) {
  const shifted = new Date(Number(now) + 8 * 60 * 60 * 1000);
  const year = shifted.getUTCFullYear();
  const month = String(shifted.getUTCMonth() + 1).padStart(2, '0');
  const day = String(shifted.getUTCDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
}
