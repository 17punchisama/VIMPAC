import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from './client';
import { realApi } from './real';
import { FORBIDDEN_ORIGIN_TEXT, loginErrorMessage } from '../lib/errors';
import { formatDateTime, TIME_UNSYNCED_TEXT } from '../lib/format';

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
  it('maps 403 forbidden_origin on a state-changing request to a clear English message', async () => {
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
    expect((await errorOf(realApi.downloadRaw(1, 2))).message).toBe('This event has no raw data');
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
    expect(m401).toContain('Wrong username or password');
    expect(m401).toContain('wait');
    expect(loginErrorMessage(new ApiError('http', 429, 'x', 'rate_limited', 30))).toContain('Wait 30 seconds');
    expect(loginErrorMessage(new ApiError('http', 429, 'x', 'rate_limited'))).toContain('Wait a moment and try again');
    expect(loginErrorMessage(new ApiError('http', 403, 'x', 'forbidden_origin'))).toBe(FORBIDDEN_ORIGIN_TEXT);
    expect(loginErrorMessage(new ApiError('network', 0, 'x'))).toContain('Cannot reach the device');
  });
});

describe('nullable times (null = wall time not synced)', () => {
  it('never renders an invalid date', () => {
    expect(formatDateTime(null)).toBe(TIME_UNSYNCED_TEXT);
    expect(formatDateTime(undefined)).toBe(TIME_UNSYNCED_TEXT);
    expect(formatDateTime('not a date')).toBe(TIME_UNSYNCED_TEXT);
    expect(formatDateTime('2026-01-02T03:04:00Z')).not.toContain('NaN');
  });

});
