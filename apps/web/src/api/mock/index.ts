import { ApiError, type ApiClient, type LiveSource } from '../client';
import type {
  AnomalyScore,
  BaselineStatus,
  DetectorSettings,
  DeviceInfo,
  Event,
  LatestSignal,
  Machine,
  MachineOverview,
  MachineState,
  SensorConfig,
  User,
} from '../types';
import type { Scenario } from './scenarios';
import { mulberry32, synthFrame, synthSignal } from './signal';

/**
 * In-repo mock of the openapi.yaml responses (msw is not an approved dependency).
 * ADR 0002: only the active machine has live state; every other machine is `no_data`.
 * "offline" is not a machine state: in that scenario every request fails like an
 * unreachable device and the client derives the offline banner from the failures.
 */
export { SCENARIOS, type Scenario } from './scenarios';

export const DEMO_USER = 'demo';
export const DEMO_PASSWORD = 'demo1234';
const MAX_LOGIN_FAILURES = 5;
const MIN = 60_000;

export interface MockOptions {
  scenario?: Scenario;
  latencyMs?: number;
  liveIntervalMs?: number;
  now?: () => number;
}

export interface MockHandle {
  api: ApiClient;
  live: LiveSource;
  setScenario(s: Scenario): void;
  getScenario(): Scenario;
  /** Simulate the per-IP rate limit (429 + Retry-After) on login; null turns it off. */
  setRateLimit(retryAfterSec: number | null): void;
  demo: { username: string; password: string };
}

const ORDER: Record<MachineState, number> = { anomaly: 0, watch: 1, no_data: 2, normal: 3 };

function httpError(status: number, message: string, code: string): ApiError {
  return new ApiError('http', status, message, code);
}

export function createMockApi(opts: MockOptions = {}): MockHandle {
  const now = opts.now ?? Date.now;
  const latency = opts.latencyMs ?? 0;
  let scenario: Scenario = opts.scenario ?? 'normal';
  let loggedIn = false;
  let loginFailures = 0;
  let rateLimitRetryAfter: number | null = null;
  let activeId: number | null = scenario === 'no_data' ? null : 1;
  let sensor: SensorConfig = { sample_rate_hz: 500, range_g: 4 };
  let nextId = 10;

  const users: User[] = [
    { id: 1, username: DEMO_USER, role: 'super_admin', created_at: new Date(now() - 30 * 86_400_000).toISOString() },
    { id: 2, username: 'operator', role: 'user', created_at: new Date(now() - 10 * 86_400_000).toISOString() },
  ];
  const baseMachines: { id: number; name: string; lastSeen: number | null }[] = [
    { id: 1, name: 'เครื่อง A (ปั๊มน้ำ)', lastSeen: null },
    { id: 2, name: 'เครื่อง B (พัดลมระบายอากาศ)', lastSeen: now() - 26 * 3_600_000 },
    { id: 3, name: 'เครื่อง C (คอมเพรสเซอร์)', lastSeen: now() - 3 * 86_400_000 },
    { id: 4, name: 'เครื่อง D (สายพานลำเลียง)', lastSeen: null },
  ];
  const baselines = new Map<number, BaselineStatus>([
    [1, { state: 'ready', windows_collected: 120, window_count: 120, created_at: new Date(now() - 5 * 86_400_000).toISOString() }],
    [2, { state: 'idle', windows_collected: 0, window_count: null, created_at: null }],
  ]);
  const detectors = new Map<number, DetectorSettings>();
  const events: Event[] = [
    { id: 3, started_at: new Date(now() - 2 * 3_600_000).toISOString(), ended_at: new Date(now() - 2 * 3_600_000 + 4 * MIN).toISOString(), machine_id: 1, kind: 'anomaly', time_synced: false, peak_score: 1.42, false_alarm: false, has_raw: true, detector: 'statistical', sensitivity: 'medium' },
    { id: 2, started_at: new Date(now() - 26 * 3_600_000).toISOString(), ended_at: new Date(now() - 26 * 3_600_000 + 2 * MIN).toISOString(), machine_id: 1, kind: 'anomaly', time_synced: true, peak_score: 1.08, false_alarm: true, has_raw: false, detector: 'statistical', sensitivity: 'medium' },
    { id: 1, started_at: new Date(now() - 3 * 86_400_000).toISOString(), ended_at: new Date(now() - 3 * 86_400_000 + 9 * MIN).toISOString(), machine_id: 1, kind: 'error', time_synced: true, peak_score: null, false_alarm: false, has_raw: false, detector: 'statistical', sensitivity: 'medium' },
  ];

  const timeSynced = () => scenario !== 'time_unsynced';
  const activeState = (): MachineState =>
    scenario === 'watch' ? 'watch' : scenario === 'anomaly' ? 'anomaly' : 'normal';
  const stateOf = (id: number): MachineState => (id === activeId ? activeState() : 'no_data');

  const wait = async () => {
    if (latency > 0) await new Promise((r) => setTimeout(r, latency));
  };
  const guard = async () => {
    await wait();
    if (scenario === 'offline') throw new ApiError('network', 0, 'ติดต่ออุปกรณ์ไม่ได้');
    if (!loggedIn) throw httpError(401, 'ยังไม่ได้เข้าสู่ระบบ', 'unauthorized');
  };
  const machine = (id: number): Machine => {
    const m = baseMachines.find((x) => x.id === id);
    if (!m) throw httpError(404, 'ไม่พบเครื่องจักร', 'not_found');
    const active = id === activeId;
    return {
      id,
      name: m.name,
      state: stateOf(id),
      active,
      last_update: active ? new Date(now()).toISOString() : m.lastSeen ? new Date(m.lastSeen).toISOString() : null,
      has_baseline: baselines.get(id)?.state === 'ready',
    };
  };
  const detector = (id: number): DetectorSettings => {
    let d = detectors.get(id);
    if (!d) {
      d = { detector: 'statistical', sensitivity: 'medium', consecutive_windows: 3, model_name: 'model.onnx', model_version: '0.1.0' };
      detectors.set(id, d);
    }
    return d;
  };
  const baselineOf = (id: number): BaselineStatus =>
    baselines.get(id) ?? { state: 'idle', windows_collected: 0, window_count: null, created_at: null };
  const collecting = () => [...baselines.values()].some((b) => b.state === 'collecting');

  const scoresFor = (id: number): AnomalyScore[] => {
    const st = stateOf(id) === 'no_data' ? 'normal' : stateOf(id);
    const rnd = mulberry32(id);
    const out: AnomalyScore[] = [];
    const n = 96;
    for (let i = 0; i < n; i++) {
      const tail = i / n > 0.8 ? (i / n - 0.8) / 0.2 : 0;
      const lift = st === 'anomaly' ? 0.9 : st === 'watch' ? 0.45 : 0;
      out.push({
        window_index: i,
        time: new Date(now() - (n - i) * 5 * MIN).toISOString(),
        detector: 'statistical',
        score: Number((0.25 + rnd() * 0.15 + lift * tail).toFixed(3)),
        threshold: 0.8,
      });
    }
    return out;
  };
  const latest = (): LatestSignal => {
    const sig = synthSignal(activeState(), sensor.sample_rate_hz ?? 500, Math.floor(now() / 1000));
    return { sample_rate_hz: sensor.sample_rate_hz ?? 500, axes: sig };
  };

  const api: ApiClient = {
    async login(username, password) {
      await wait();
      if (scenario === 'offline') throw new ApiError('network', 0, 'ติดต่ออุปกรณ์ไม่ได้');
      // Per-IP rate limit is the only login case that answers 429 (with Retry-After).
      if (rateLimitRetryAfter !== null) {
        throw new ApiError('http', 429, 'rate limited', 'rate_limited', rateLimitRetryAfter);
      }
      // Lockout/backoff after repeated failures answers the same 401 as a wrong password (never 429).
      if (loginFailures >= MAX_LOGIN_FAILURES) throw httpError(401, 'ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง', 'invalid_credentials');
      if (username !== DEMO_USER || password !== DEMO_PASSWORD) {
        loginFailures++;
        throw httpError(401, 'ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง', 'invalid_credentials');
      }
      loginFailures = 0;
      loggedIn = true;
    },
    async logout() {
      await wait();
      loggedIn = false;
    },
    async me() {
      await guard();
      return users[0];
    },
    async listUsers() {
      await guard();
      return users.map((u) => ({ ...u }));
    },
    async createUser(username) {
      await guard();
      const u: User = { id: nextId++, username, role: 'user', created_at: new Date(now()).toISOString() };
      users.push(u);
      return { ...u };
    },
    async deleteUser(id) {
      await guard();
      if (users.length <= 1) throw httpError(409, 'ลบผู้ใช้คนสุดท้ายไม่ได้', 'last_user');
      const i = users.findIndex((u) => u.id === id);
      if (i >= 0) users.splice(i, 1);
    },
    async listMachines() {
      await guard();
      return baseMachines.map((m) => machine(m.id)).sort((a, b) => ORDER[a.state] - ORDER[b.state] || a.id - b.id);
    },
    async machineSummary() {
      await guard();
      const ms = baseMachines.map((m) => machine(m.id));
      const c = (s: MachineState) => ms.filter((m) => m.state === s).length;
      return { normal: c('normal'), watch: c('watch'), anomaly: c('anomaly'), no_data: c('no_data'), total: ms.length };
    },
    async createMachine(name) {
      await guard();
      const id = nextId++;
      baseMachines.push({ id, name, lastSeen: null });
      return machine(id);
    },
    async activateMachine(id) {
      await guard();
      machine(id);
      if (collecting()) throw httpError(409, 'กำลังเก็บ baseline อยู่ เปลี่ยนเครื่องที่ติดเซ็นเซอร์ไม่ได้', 'baseline_collecting');
      const prev = activeId;
      if (prev !== null && prev !== id) {
        const pm = baseMachines.find((m) => m.id === prev);
        if (pm) pm.lastSeen = now();
      }
      activeId = id;
    },
    async machineOverview(id): Promise<MachineOverview> {
      await guard();
      const m = machine(id);
      const device = await api.device();
      const base = { machine: m, device, latest_events: events.filter((e) => e.machine_id === id).slice(0, 3) };
      if (!m.active) return { ...base, score: null, stats: null, latest_signal: null };
      const scores = scoresFor(id);
      const st = m.state;
      return {
        ...base,
        score: scores[scores.length - 1],
        stats:
          st === 'anomaly'
            ? { rms: 0.92, dominant_frequency: 95, crest_factor: 4.8, kurtosis: 6.3 }
            : st === 'watch'
              ? { rms: 0.55, dominant_frequency: 95, crest_factor: 3.4, kurtosis: 4.1 }
              : { rms: 0.38, dominant_frequency: 25, crest_factor: 2.6, kurtosis: 3.0 },
        latest_signal: latest(),
      };
    },
    async device(): Promise<DeviceInfo> {
      await guard();
      return { device_id: 'pi-demo-0001', domain: 'pump-x.vimpac.site', sensor_model: 'MPU6050' };
    },
    async deviceStatus() {
      await guard();
      return {
        active_machine_id: activeId,
        state: activeId === null ? 'no_data' : activeState(),
        last_update: new Date(now()).toISOString(),
        time_synced: timeSynced(),
        sensor_ok: true,
        remote_ok: true,
      };
    },
    async getSensorConfig() {
      await guard();
      return { ...sensor };
    },
    async putSensorConfig(cfg) {
      await guard();
      if (collecting()) throw httpError(409, 'กำลังเก็บ baseline อยู่ แก้ค่า Sensor ไม่ได้', 'baseline_collecting');
      sensor = { ...cfg };
    },
    async latestSignal() {
      await guard();
      if (activeId === null) throw httpError(404, 'ยังไม่มีเครื่องที่ติดเซ็นเซอร์', 'no_active_machine');
      return latest();
    },
    async anomalyScores(id) {
      await guard();
      machine(id);
      return scoresFor(id);
    },
    async events(id, f = {}) {
      await guard();
      machine(id);
      let list = events.filter((e) => e.machine_id === id);
      if (f.false_alarm !== undefined) list = list.filter((e) => e.false_alarm === f.false_alarm);
      if (f.has_raw !== undefined) list = list.filter((e) => e.has_raw === f.has_raw);
      if (f.limit !== undefined) list = list.slice(0, f.limit);
      return list.map((e) => ({ ...e }));
    },
    async markFalseAlarm(id, eventId) {
      await guard();
      const e = events.find((x) => x.id === eventId && x.machine_id === id);
      if (!e) throw httpError(404, 'ไม่พบเหตุการณ์', 'not_found');
      e.false_alarm = true;
    },
    async downloadRaw(id, eventId) {
      await guard();
      const e = events.find((x) => x.id === eventId && x.machine_id === id);
      if (!e || !e.has_raw) throw httpError(404, 'ไม่มีข้อมูล raw ของเหตุการณ์นี้', 'not_found');
      const sig = synthSignal('anomaly', sensor.sample_rate_hz ?? 500, eventId);
      const rows = sig.waveform.x.slice(0, 32).map((x, i) => `${i},${x},${sig.waveform.y[i]},${sig.waveform.z[i]}`);
      return { csv: ['seq,x,y,z', ...rows].join('\n') + '\n', filename: `event-${eventId}-raw.csv`, timeSynced: e.time_synced };
    },
    async baselineStatus(id) {
      await guard();
      machine(id);
      const b = baselineOf(id);
      if (b.state === 'collecting') {
        b.windows_collected += 5;
        baselines.set(id, b);
      }
      return { ...b };
    },
    async baselineStart(id) {
      await guard();
      machine(id);
      if (id !== activeId) throw httpError(409, 'ต้องติดเซ็นเซอร์ที่เครื่องนี้ก่อน', 'not_active');
      if (collecting()) throw httpError(409, 'กำลังเก็บ baseline อยู่แล้ว', 'baseline_collecting');
      baselines.set(id, { state: 'collecting', windows_collected: 0, window_count: null, created_at: null });
    },
    async baselineStop(id, cancel) {
      await guard();
      const b = baselineOf(id);
      if (b.state !== 'collecting') return;
      if (cancel) baselines.set(id, { state: 'idle', windows_collected: 0, window_count: null, created_at: null });
      else
        baselines.set(id, {
          state: 'ready',
          windows_collected: b.windows_collected,
          window_count: b.windows_collected,
          created_at: new Date(now()).toISOString(),
        });
    },
    async getDetector(id) {
      await guard();
      machine(id);
      return { ...detector(id) };
    },
    async putDetector(id, s) {
      await guard();
      machine(id);
      const d = detector(id);
      d.detector = s.detector;
      d.sensitivity = s.sensitivity;
      d.consecutive_windows = s.consecutive_windows;
    },
    async activeModel() {
      await guard();
      return { model_name: 'model.onnx', version: '0.1.0', checksum_ok: true };
    },
    async networkStatus() {
      await guard();
      return { wifi_connected: true, ssid: 'VIMPAC-Factory', remote_connected: true };
    },
  };

  const live: LiveSource = {
    connect(onFrame, onClose) {
      let seq = 0;
      let closed = false;
      const tick = () => {
        if (closed) return;
        if (scenario === 'offline' || !loggedIn) {
          closed = true;
          clearInterval(timer);
          onClose();
          return;
        }
        if (activeId === null) return;
        onFrame(synthFrame(activeId, activeState(), sensor.sample_rate_hz ?? 500, seq++, timeSynced()));
      };
      const timer = setInterval(tick, opts.liveIntervalMs ?? 400);
      return {
        close() {
          closed = true;
          clearInterval(timer);
        },
      };
    },
  };

  return {
    api,
    live,
    getScenario: () => scenario,
    setRateLimit(sec) {
      rateLimitRetryAfter = sec;
    },
    demo: { username: DEMO_USER, password: DEMO_PASSWORD },
    setScenario(s) {
      scenario = s;
      if (s === 'no_data') activeId = null;
      else if (activeId === null) activeId = 1;
    },
  };
}
