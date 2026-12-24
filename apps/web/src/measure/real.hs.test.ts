import { afterEach, describe, expect, it, vi } from 'vitest';
import { realMeasureApi } from './api';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const CFG = { a: { volts: 0, value: 0 }, b: { volts: 5, value: 20 } } as const;
const SETUP = { durationSec: 30, point: 'motor 1', machineId: 'M1' };
const state = (s: string, extra: object = {}) => ({ state: s, message: null, progress: null, current: null, live: null, result: null, config: CFG, configured: true, ...extra });

describe('real reference-sensor client', () => {
  it('reads and saves the mapping', async () => {
    const calls: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? 'GET'} ${url} ${init?.body ?? ''}`);
        return json(CFG);
      }),
    );
    expect(await realMeasureApi.hsConfig()).toEqual(CFG);
    expect(await realMeasureApi.saveHsConfig(CFG)).toEqual(CFG);
    expect(calls).toEqual(['GET /api/v1/calibration/hs/config ', `PUT /api/v1/calibration/hs/config ${JSON.stringify(CFG)}`]);
  });

  it('lists and deletes stored readings', async () => {
    const calls: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? 'GET'} ${url}`);
        return init?.method === 'DELETE' ? new Response(null, { status: 204 }) : json([{ id: 3 }]);
      }),
    );
    expect(await realMeasureApi.hsReadings()).toEqual([{ id: 3 }]);
    await realMeasureApi.deleteHsReading(3);
    expect(calls).toEqual(['GET /api/v1/calibration/hs/readings', 'DELETE /api/v1/calibration/hs/readings/3']);
  });

  it('starts with the duration, polls, and stops polling once the recording is done', async () => {
    vi.useFakeTimers();
    const calls: string[] = [];
    let polls = 0;
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? 'GET'} ${url} ${init?.body ?? ''}`.trim());
        if (url.endsWith('/hs/frame')) return json(++polls < 3 ? state('running') : state('done'));
        return json({}, 202);
      }),
    );
    const states: string[] = [];
    realMeasureApi.startHs(SETUP, (s) => states.push(s.state), () => states.push('error'));
    await vi.advanceTimersByTimeAsync(6500);
    expect(calls[0]).toBe(`POST /api/v1/calibration/hs/start ${JSON.stringify({ duration_s: 30, point: 'motor 1', machine_id: 'M1' })}`);
    expect(states).toEqual(['running', 'running', 'done']);
    expect(calls.filter((c) => c.includes('/hs/frame'))).toHaveLength(3);
  });

  it('starts a live view with a null duration', async () => {
    vi.useFakeTimers();
    const calls: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? 'GET'} ${url} ${init?.body ?? ''}`.trim());
        return url.endsWith('/hs/frame') ? json(state('running')) : json({}, 202);
      }),
    );
    const h = realMeasureApi.startHs({ durationSec: null, point: '', machineId: null }, () => undefined, () => undefined);
    await vi.advanceTimersByTimeAsync(1500);
    expect(calls[0]).toBe(`POST /api/v1/calibration/hs/start ${JSON.stringify({ duration_s: null, point: '', machine_id: null })}`);
    h.cancel();
  });

  it('releases the converter on cancel', async () => {
    vi.useFakeTimers();
    const calls: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? 'GET'} ${url}`);
        return url.endsWith('/hs/frame') ? json(state('running')) : json({}, 202);
      }),
    );
    const h = realMeasureApi.startHs(SETUP, () => undefined, () => undefined);
    await vi.advanceTimersByTimeAsync(1500);
    h.cancel();
    await vi.advanceTimersByTimeAsync(2000);
    expect(calls.at(-1)).toBe('POST /api/v1/calibration/hs/stop');
  });

  it('turns an unreachable ADS1115 into a plain explanation', async () => {
    vi.useFakeTimers();
    vi.stubGlobal('fetch', vi.fn(async (url: string) => (url.endsWith('/hs/frame') ? json(state('error', { message: 'hs_unavailable' })) : json({}, 202))));
    const errors: string[] = [];
    realMeasureApi.startHs(SETUP, () => undefined, (e) => errors.push(e.message));
    await vi.advanceTimersByTimeAsync(1500);
    expect(errors).toHaveLength(1);
    expect(errors[0]).toMatch(/ADS1115 wiring/);
  });
});
