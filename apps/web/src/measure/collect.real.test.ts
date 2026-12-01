import { afterEach, describe, expect, it, vi } from 'vitest';
import { realMeasureApi } from './api';

afterEach(() => vi.unstubAllGlobals());

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

describe('real collect client', () => {
  it('starts, waits for the sensor, records on request and reports the finished file', async () => {
    const calls: string[] = [];
    const states = ['calibrating', 'waiting', 'recording', 'done'];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? 'GET'} ${url}`);
        if (url.endsWith('/collect/status')) {
          const state = states.shift() ?? 'done';
          return json({
            state,
            duration_s: 10,
            elapsed_s: 4,
            message: null,
            result: { filename: 'a.csv', label: 'unbalance', machine: 'M', duration_s: 10, rows: 9000, size_bytes: 300000, recorded_at: '2026-12-01T00:00:00Z' },
          });
        }
        return json({ state: 'calibrating' }, 202);
      }),
    );
    const seen: string[] = [];
    const done = await new Promise<{ label: string; rows: number } | null>((resolve, reject) => {
      const h = realMeasureApi.startCollect(
        { machineId: '1', machineName: 'M', durationSec: 10, filename: 'a', label: 'UNBALANCE' },
        {
          onState: (s) => {
            seen.push(s);
            if (s === 'waiting') void h.record();
          },
          onProgress: () => undefined,
          onDone: resolve,
          onError: reject,
        },
      );
    });
    expect(seen).toEqual(['calibrating', 'waiting', 'recording']);
    expect(done).toMatchObject({ label: 'UNBALANCE', rows: 9000 });
    expect(calls[0]).toBe('POST /api/v1/collect');
    expect(calls).toContain('POST /api/v1/collect/record');
  });

  it('turns an error code into an English message', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => (url.endsWith('/status') ? json({ state: 'error', message: 'calibration_failed' }) : json({}, 202))),
    );
    const err = await new Promise<Error>((resolve) => {
      realMeasureApi.startCollect(
        { machineId: '', durationSec: 5, filename: 'a', label: 'NORMAL' },
        { onState: () => undefined, onProgress: () => undefined, onDone: () => undefined, onError: resolve },
      );
    });
    expect(err.message).toContain('Turn the motor off');
  });
});
