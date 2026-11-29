import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './client';
import { realApi } from './real';
import { FORBIDDEN_ORIGIN_TEXT, loginErrorMessage } from '../lib/errors';
import { formatDateTime, TIME_UNSYNCED_TEXT } from '../lib/format';
import { scoreTicks } from '../pages/Overview';
import { updatedText } from '../pages/Home';
import type { Machine } from './types';

function stubFetch(status: number, body?: unknown, headers: Record<string, string> = {}) {
  const fn = vi.fn(async () => new Response(body === undefined ? null : JSON.stringify(body), { status, headers }));
  vi.stubGlobal('fetch', fn);
  return fn;
}

async function errorOf(p: Promise<unknown>): Promise<ApiError> {
  try {
    await p;
  } catch (e) {
    return e as ApiError;
  }
  throw new Error('expected rejection');
}

afterEach(() => vi.unstubAllGlobals());

describe('real client errors', () => {
  it('maps 403 forbidden_origin on a state-changing request to a clear Thai message', async () => {
    stubFetch(403, { code: 'forbidden_origin', message: 'Origin not allowed' });
    const e = await errorOf(realApi.baselineStart(1));
    expect([e.status, e.code, e.message]).toEqual([403, 'forbidden_origin', FORBIDDEN_ORIGIN_TEXT]);
  });

  it('keeps the server message for other errors and reads Retry-After on 429', async () => {
    stubFetch(429, { code: 'rate_limited', message: 'too many' }, { 'Retry-After': '12' });
    const e = await errorOf(realApi.login('a', 'b'));
    expect([e.status, e.code, e.retryAfterSec, e.message]).toEqual([429, 'rate_limited', 12, 'too many']);
  });

  it('ignores a Retry-After that is not delta-seconds', async () => {
    stubFetch(429, { code: 'rate_limited' }, { 'Retry-After': 'Wed, 21 Oct 2026 07:28:00 GMT' });
    expect((await errorOf(realApi.login('a', 'b'))).retryAfterSec).toBeUndefined();
  });

  it('accepts response bodies on actions that used to be empty (login returns the user)', async () => {
    stubFetch(200, { id: 1, username: 'demo' });
    await expect(realApi.login('demo', 'x')).resolves.toBeDefined();
  });

  it('download: 403 is the forbidden-origin text and 404 says there is no raw data', async () => {
    stubFetch(403, { code: 'forbidden_origin' });
    expect((await errorOf(realApi.downloadRaw(1, 2))).message).toBe(FORBIDDEN_ORIGIN_TEXT);
    stubFetch(404, { code: 'not_found' });
    expect((await errorOf(realApi.downloadRaw(1, 2))).message).toBe('เหตุการณ์นี้ไม่มีข้อมูล raw');
  });

  it('download: reads the X-Time-Synced header', async () => {
    const fn = vi.fn(async () => new Response('a,b\n', { status: 200, headers: { 'X-Time-Synced': 'false' } }));
    vi.stubGlobal('fetch', fn);
    expect((await realApi.downloadRaw(1, 2)).timeSynced).toBe(false);
  });
});

describe('login messages', () => {
  it('401 (wrong credentials or backoff) and 429 (rate limit, with and without Retry-After) differ', () => {
    const m401 = loginErrorMessage(new ApiError('http', 401, 'x', 'invalid_credentials'));
    expect(m401).toContain('ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง');
    expect(m401).toContain('รอสักครู่');
    expect(loginErrorMessage(new ApiError('http', 429, 'x', 'rate_limited', 30))).toContain('รออีก 30 วินาที');
    expect(loginErrorMessage(new ApiError('http', 429, 'x', 'rate_limited'))).toContain('รอสักครู่แล้วลองใหม่');
    expect(loginErrorMessage(new ApiError('http', 403, 'x', 'forbidden_origin'))).toBe(FORBIDDEN_ORIGIN_TEXT);
    expect(loginErrorMessage(new ApiError('network', 0, 'x'))).toContain('ติดต่ออุปกรณ์ไม่ได้');
  });
});

describe('nullable times (null = wall time not synced)', () => {
  const machine = (over: Partial<Machine>): Machine =>
    ({ id: 1, name: 'A', state: 'normal', active: true, last_update: null, ...over }) as Machine;

  it('never renders an invalid date', () => {
    expect(formatDateTime(null)).toBe(TIME_UNSYNCED_TEXT);
    expect(formatDateTime(undefined)).toBe(TIME_UNSYNCED_TEXT);
    expect(formatDateTime('not a date')).toBe(TIME_UNSYNCED_TEXT);
    expect(formatDateTime('2026-01-02T03:04:00Z')).not.toContain('NaN');
  });

  it('score chart ticks and machine update text survive null times', () => {
    expect(scoreTicks([null, null, null])?.map((t) => t.label)).toEqual([TIME_UNSYNCED_TEXT, TIME_UNSYNCED_TEXT, TIME_UNSYNCED_TEXT]);
    expect(updatedText(machine({}))).toBe(`อัปเดตล่าสุด ${TIME_UNSYNCED_TEXT}`);
    expect(updatedText(machine({ state: 'no_data' }))).toBe('ยังไม่เคยมีข้อมูล');
  });
});
