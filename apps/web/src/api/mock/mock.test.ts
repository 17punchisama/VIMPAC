import { describe, expect, it, vi } from 'vitest';
import { ApiError } from '../client';
import { connection, tracked } from '../connection';
import { resolveMode } from '../index';
import { createMockApi, DEMO_PASSWORD, DEMO_USER, SCENARIOS, type Scenario } from './index';

async function loggedIn(scenario: Scenario = 'normal') {
  const h = createMockApi({ scenario });
  await h.api.login(DEMO_USER, DEMO_PASSWORD);
  return h;
}

async function errorOf(p: Promise<unknown>): Promise<ApiError> {
  try {
    await p;
  } catch (e) {
    return e as ApiError;
  }
  throw new Error('expected rejection');
}

describe('mock auth', () => {
  it('rejects every protected call before login with 401', async () => {
    const { api } = createMockApi();
    for (const call of [api.me(), api.listMachines(), api.deviceStatus(), api.networkStatus()]) {
      const e = await errorOf(call);
      expect(e.status).toBe(401);
    }
  });

  it('rejects wrong credentials with 401 and locks out with 429 after repeated failures', async () => {
    const { api } = createMockApi();
    expect((await errorOf(api.login('demo', 'wrong'))).status).toBe(401);
    for (let i = 0; i < 4; i++) await errorOf(api.login('demo', 'wrong'));
    expect((await errorOf(api.login(DEMO_USER, DEMO_PASSWORD))).status).toBe(429);
  });

  it('logs in and out', async () => {
    const { api } = await loggedIn();
    expect((await api.me()).username).toBe(DEMO_USER);
    await api.logout();
    expect((await errorOf(api.me())).status).toBe(401);
  });

  it('does not delete the last user', async () => {
    const { api } = await loggedIn();
    const users = await api.listUsers();
    await api.deleteUser(users[1].id);
    expect((await errorOf(api.deleteUser(users[0].id))).status).toBe(409);
  });
});

describe('mock scenarios follow ADR 0002', () => {
  it.each<Scenario>(['normal', 'watch', 'anomaly', 'time_unsynced'])(
    '%s: only the active machine has a state, the rest are no_data',
    async (scenario) => {
      const { api } = await loggedIn(scenario);
      const ms = await api.listMachines();
      const active = ms.filter((m) => m.active);
      expect(active).toHaveLength(1);
      expect(ms.filter((m) => !m.active).every((m) => m.state === 'no_data')).toBe(true);
      expect(active[0].state).toBe(scenario === 'time_unsynced' ? 'normal' : scenario);
    },
  );

  it('no_data: nothing is active and all machines are no_data (not offline)', async () => {
    const { api } = await loggedIn('no_data');
    const ms = await api.listMachines();
    expect(ms.every((m) => m.state === 'no_data' && !m.active)).toBe(true);
    const st = await api.deviceStatus();
    expect(st.active_machine_id).toBeNull();
    expect(st.state).toBe('no_data');
    expect((await errorOf(api.latestSignal())).status).toBe(404);
  });

  it('offline: every request fails as a network error', async () => {
    const h = await loggedIn();
    h.setScenario('offline');
    const e = await errorOf(h.api.listMachines());
    expect(e.kind).toBe('network');
    expect((await errorOf(h.api.login('a', 'b'))).kind).toBe('network');
  });

  it('time_unsynced: device status flags the clock', async () => {
    const { api } = await loggedIn('time_unsynced');
    expect((await api.deviceStatus()).time_synced).toBe(false);
    expect((await (await loggedIn('normal')).api.deviceStatus()).time_synced).toBe(true);
  });

  it('lists machines in attention order and the summary adds up', async () => {
    const { api } = await loggedIn('anomaly');
    const ms = await api.listMachines();
    expect(ms[0].state).toBe('anomaly');
    const s = await api.machineSummary();
    expect(s.anomaly + s.watch + s.normal + s.no_data).toBe(s.total);
    expect(s).toMatchObject({ anomaly: 1, no_data: 3, total: 4 });
  });

  it('every scenario name is selectable', async () => {
    for (const s of SCENARIOS.filter((x) => x !== 'offline')) await loggedIn(s);
  });
});

describe('mock machine and baseline behaviour', () => {
  it('moving the sensor makes the old machine no_data and keeps its last seen time', async () => {
    const { api } = await loggedIn();
    await api.activateMachine(2);
    const ms = await api.listMachines();
    expect(ms.find((m) => m.id === 2)?.active).toBe(true);
    const a = ms.find((m) => m.id === 1)!;
    expect(a.state).toBe('no_data');
    expect(a.last_update).not.toBeNull();
  });

  it('overview of a non-active machine has no live data', async () => {
    const { api } = await loggedIn();
    const o = await api.machineOverview(3);
    expect(o.machine.state).toBe('no_data');
    expect(o.stats).toBeNull();
    expect(o.latest_signal).toBeNull();
  });

  it('baseline lifecycle: start, progress, stop builds, cancel resets', async () => {
    const { api } = await loggedIn();
    await api.baselineStart(1);
    expect((await api.baselineStatus(1)).state).toBe('collecting');
    expect((await api.baselineStatus(1)).windows_collected).toBeGreaterThan(0);
    await api.baselineStop(1, false);
    const ready = await api.baselineStatus(1);
    expect(ready.state).toBe('ready');
    expect(ready.window_count).toBe(ready.windows_collected);
    await api.baselineStart(1);
    await api.baselineStop(1, true);
    expect((await api.baselineStatus(1)).state).toBe('idle');
  });

  it('answers 409 for conflicting actions while collecting a baseline', async () => {
    const { api } = await loggedIn();
    await api.baselineStart(1);
    expect((await errorOf(api.activateMachine(2))).status).toBe(409);
    expect((await errorOf(api.putSensorConfig({ sample_rate_hz: 200, range_g: 2 }))).status).toBe(409);
  });

  it('refuses a baseline on a machine without the sensor', async () => {
    const { api } = await loggedIn();
    expect((await errorOf(api.baselineStart(3))).status).toBe(409);
  });

  it('marks a false alarm and filters events', async () => {
    const { api } = await loggedIn();
    await api.markFalseAlarm(1, 3);
    const fa = await api.events(1, { false_alarm: true });
    expect(fa.map((e) => e.id).sort()).toEqual([2, 3]);
    expect((await api.events(1, { has_raw: true })).every((e) => e.has_raw)).toBe(true);
  });

  it('downloads raw CSV only for events with raw data and carries the time-sync flag', async () => {
    const { api } = await loggedIn();
    const raw = await api.downloadRaw(1, 3);
    expect(raw.csv.startsWith('seq,x,y,z\n')).toBe(true);
    expect(raw.timeSynced).toBe(false);
    expect((await errorOf(api.downloadRaw(1, 2))).status).toBe(404);
  });

  it('adds a machine by name only', async () => {
    const { api } = await loggedIn();
    const m = await api.createMachine('เครื่อง E');
    expect(m).toMatchObject({ name: 'เครื่อง E', state: 'no_data', active: false });
    expect((await api.machineSummary()).total).toBe(5);
  });

  it('live source pushes frames for the active machine and closes when offline', async () => {
    vi.useFakeTimers();
    try {
      const h = createMockApi({ liveIntervalMs: 100 });
      await h.api.login(DEMO_USER, DEMO_PASSWORD);
      const frames: number[] = [];
      const onClose = vi.fn();
      h.live.connect((f) => frames.push(f.waveform.x.length), onClose);
      vi.advanceTimersByTime(350);
      expect(frames.length).toBe(3);
      expect(frames.every((n) => n === 256)).toBe(true);
      h.setScenario('offline');
      vi.advanceTimersByTime(150);
      expect(onClose).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });
});

describe('connection tracking', () => {
  it('derives offline from network errors, clears on success, and reports 401 separately', async () => {
    connection.reset();
    const h = await loggedIn();
    const api = tracked(h.api);
    const unauth = vi.fn();
    const off = connection.onUnauthorized(unauth);
    await api.listMachines();
    expect(connection.getSnapshot().offline).toBe(false);
    expect(connection.getSnapshot().lastOkAt).not.toBeNull();
    h.setScenario('offline');
    await errorOf(api.listMachines());
    expect(connection.getSnapshot().offline).toBe(true);
    expect(connection.getSnapshot().lastOkAt).not.toBeNull();
    h.setScenario('normal');
    await api.listMachines();
    expect(connection.getSnapshot().offline).toBe(false);
    await api.logout();
    await errorOf(api.listMachines());
    expect(unauth).toHaveBeenCalledTimes(1);
    off();
  });
});

describe('api mode', () => {
  it('defaults to mock in dev and real in production builds, and honours VITE_API_MODE', () => {
    expect(resolveMode({ MODE: 'development' })).toBe('mock');
    expect(resolveMode({ MODE: 'production' })).toBe('real');
    expect(resolveMode({ MODE: 'real' })).toBe('real');
    expect(resolveMode({ MODE: 'production', VITE_API_MODE: 'mock' })).toBe('mock');
    expect(resolveMode({ MODE: 'development', VITE_API_MODE: 'real' })).toBe('real');
  });
});
