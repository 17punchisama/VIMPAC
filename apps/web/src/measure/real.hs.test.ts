import { afterEach, describe, expect, it, vi } from 'vitest';
import { realMeasureApi } from './api';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
const CFG = { quantity: 'accel_g', a: { volts: 2.5, value: 0 }, b: { volts: 2.6, value: 1 }, lowpass_hz: 723.4, highpass_hz: null } as const;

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

  it('starts, polls, passes states on and releases the port on cancel', async () => {
    vi.useFakeTimers();
    const calls: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? 'GET'} ${url}`);
        if (url.endsWith('/hs/frame')) return json({ state: 'running', message: null, frame: null, config: CFG, configured: true });
        return json({}, 202);
      }),
    );
    const states: string[] = [];
    const h = realMeasureApi.startHs({ rpm: 1500, supplyHz: null }, (s) => states.push(s.state), () => states.push('error'));
    await vi.advanceTimersByTimeAsync(2500);
    expect(calls[0]).toBe('POST /api/v1/calibration/hs/start');
    expect(states).toEqual(['running', 'running']);
    h.cancel();
    await vi.advanceTimersByTimeAsync(2000);
    expect(calls.at(-1)).toBe('POST /api/v1/calibration/hs/stop');
    expect(states).toHaveLength(2);
  });

  it('turns an unreachable Arduino into a plain explanation', async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => (url.endsWith('/hs/frame') ? json({ state: 'error', message: 'hs_unavailable', frame: null, config: CFG, configured: true }) : json({}, 202))),
    );
    const errors: string[] = [];
    realMeasureApi.startHs({ rpm: null, supplyHz: null }, () => undefined, (e) => errors.push(e.message));
    await vi.advanceTimersByTimeAsync(1500);
    expect(errors).toHaveLength(1);
    expect(errors[0]).toMatch(/USB cable to the Arduino/);
  });
});
