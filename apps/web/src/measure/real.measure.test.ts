import { afterEach, describe, expect, it, vi } from 'vitest';
import { realMeasureApi } from './api';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

describe('real measure client', () => {
  it('maps history from the device (snake_case) and sends machines/sessions back', async () => {
    const sent: { url: string; body: unknown }[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === 'POST') {
          sent.push({ url, body: JSON.parse(String(init.body)) });
          return json({ id: 1 }, 201);
        }
        return json([
          {
            machine: { id: 'MTR-C', name: 'Motor C', kw: 7.5, base: 'rigid', rpm: 895, supply_hz: 30, custom_limit: null },
            sessions: [{ machine_id: 'MTR-C', at: '2026-12-01T03:00:00Z', duration_s: 90, rms: 2.1, cnn: null, by: 'alice' }],
          },
        ]);
      }),
    );
    const h = await realMeasureApi.history();
    expect(h[0].machine).toMatchObject({ id: 'MTR-C', supplyHz: 30, customLimit: null });
    expect(h[0].sessions[0]).toMatchObject({ machineId: 'MTR-C', durationSec: 90, cnn: null, by: 'alice' });
    await realMeasureApi.registerMachine({ name: 'Motor C', id: 'MTR-C', kw: 7.5, base: 'rigid', rpm: 895, supplyHz: 30, customLimit: null });
    await realMeasureApi.saveSession({ machineId: 'MTR-C', at: '2026-12-01T03:00:00Z', durationSec: 90, rms: 2.1, cnn: null, by: '' });
    expect(sent[0]).toEqual({ url: '/api/v1/measure/machines', body: { id: 'MTR-C', name: 'Motor C', kw: 7.5, base: 'rigid', rpm: 895, supply_hz: 30, custom_limit: null } });
    expect(sent[1].body).toMatchObject({ machine_id: 'MTR-C', duration_s: 90, rms: 2.1, cnn: null });
  });

  it('polls the live frame, summarises the session and releases the sensor', async () => {
    vi.useFakeTimers();
    const calls: string[] = [];
    let n = 0;
    const frame = (level: number, label: string) => ({ elapsedSec: n * 2, level, cnn: { label, confidence: 0.8, probs: {} } });
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? 'GET'} ${url}`);
        if (url.endsWith('/live/frame')) {
          n += 1;
          return json({ state: 'running', message: null, frame: n === 1 ? null : frame(n === 2 ? 2 : 4, n === 2 ? 'Normal' : 'Unbalance') });
        }
        return json({}, 202);
      }),
    );
    const frames: number[] = [];
    const h = realMeasureApi.startLive({ name: 'm', id: 'm', kw: 5, base: 'rigid', rpm: 1450, supplyHz: 50, customLimit: null }, (f) => frames.push(f.level));
    await vi.advanceTimersByTimeAsync(3500);
    expect(calls[0]).toBe('POST /api/v1/measure/live/start');
    expect(frames).toEqual([2, 4]);
    const s = h.finish();
    expect(s).toMatchObject({ machineId: 'm', rms: 3, cnn: { label: 'Unbalance' } });
    expect(calls).toContain('POST /api/v1/measure/live/stop');
  });

  it('changes rpm/supply of the running session and asks for the gyroscope when wanted', async () => {
    vi.useFakeTimers();
    const sent: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === 'POST') sent.push(`${url} ${init.body ?? ''}`);
        if (url.endsWith('/live/setup')) return json({ code: 'not_running', message: 'live measuring is not running' }, 409);
        return url.endsWith('/live/frame') ? json({ state: 'running', message: null, frame: null }) : json({}, 202);
      }),
    );
    const h = realMeasureApi.startLive({ name: 'm', id: 'm', kw: 5, base: 'rigid', rpm: null, supplyHz: null, customLimit: null }, () => undefined, undefined, { gyro: true });
    await vi.advanceTimersByTimeAsync(10);
    expect(sent[0]).toBe('/api/v1/measure/live/start {"rpm":null,"supply_hz":null,"gyro":true}');
    await expect(h.update(1450, 50)).rejects.toThrow('Live measurement is not running. Start again.');
    expect(sent[1]).toBe('/api/v1/measure/live/setup {"rpm":1450,"supply_hz":50}');
    h.cancel();
  });

  it('deletes one day of a machine', async () => {
    const calls: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push(`${init?.method} ${url}`);
        return json({ deleted: 3, kept: 1 });
      }),
    );
    expect(await realMeasureApi.deleteHistoryDay('MTR C', '2026-12-08')).toEqual({ deleted: 3, kept: 1 });
    expect(calls).toEqual(['DELETE /api/v1/measure/machines/MTR%20C/sessions?date=2026-12-08']);
  });

  it('reports a sensor error from the device as a Thai message', async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string) => (url.endsWith('/live/frame') ? json({ state: 'error', message: 'sensor_unavailable', frame: null }) : json({}, 202))),
    );
    let msg = '';
    realMeasureApi.startLive({ name: 'm', id: 'm', kw: 5, base: 'rigid', rpm: null, supplyHz: null, customLimit: null }, () => undefined, (e) => (msg = e.message));
    await vi.advanceTimersByTimeAsync(1500);
    expect(msg).toContain('I2C');
  });

  it('builds the network screen from the overview and sends Wi-Fi/hotspot commands', async () => {
    const sent: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        if (init?.method === 'POST') {
          sent.push(`${url} ${init.body}`);
          return json({ status: 'accepted' }, 202);
        }
        return json({
          ssid: 'Plant',
          connected: true,
          signal: 71,
          ip: '192.168.1.7',
          hostname: 'vimpac',
          remote_connected: false,
          hotspot: { ssid: 'VIMPAC', on: false, ip: '10.42.0.1' },
          saved: [{ ssid: 'Plant', active: true, last_used: null }],
        });
      }),
    );
    const n = await realMeasureApi.network();
    expect(n).toMatchObject({ ssid: 'Plant', signal: 'Signal 71%', ip: '192.168.1.7', host: 'vimpac.local' });
    expect(n.hotspot).toEqual({ ssid: 'VIMPAC', on: false, ip: '10.42.0.1' });
    await realMeasureApi.connectSaved('Plant');
    await realMeasureApi.setHotspot(true);
    expect(sent).toEqual(['/api/v1/network/wifi/saved/connect {"ssid":"Plant"}', '/api/v1/network/hotspot {"on":true}']);
  });
});
