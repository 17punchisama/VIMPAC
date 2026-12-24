/** Deterministic demo data for the design screens. The device has no API for these yet (docs/requests.md). */
import type { Base } from './iso';
import {
  CLASS_NAMES,
  type Account,
  type AuditItem,
  type AxisValues,
  type ClassName,
  type CollectConfig,
  type CollectFile,
  type CollectHandle,
  type CollectLabel,
  type CollectOverview,
  type CollectPreview,
  type DeviceCard,
  type DeviceDetails,
  type LiveFrame,
  type LiveHandle,
  type LiveMotion,
  type AxisMotion,
  type MachineHistory,
  type MachineSetup,
  type MeasureMachine,
  type MotorPeak,
  type NetworkOverview,
  type Prediction,
  type Profile,
  type Session,
  type HsConfig,
  type HsReading,
} from './types';
import { ApiError } from '../api/client';
import { dayKey } from './format';
import type { MeasureApi } from './api';

// ---------- seeded random so demos and tests are repeatable ----------
export function rng(seed: number) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// ---------- history ----------
interface Seed {
  m: MeasureMachine;
  v: number[];
  fault: ClassName;
  /** RMS from which the model reports the fault */
  fat: number;
  c: number[];
}

const SEEDS: Seed[] = [
  { m: mm('MTR-C', 'Motor C', 7.5, 'rigid', 895, 30), v: [1.7, 1.8, 2.0, 2.3, 2.9, 3.4, 4.1, 4.6, 5.1], fault: 'Unbalance', fat: 2.8, c: [95, 94, 92, 88, 71, 79, 84, 86, 87] },
  { m: mm('MTR-B', 'Motor B', 11, 'flex', 1460, 50), v: [2.2, 2.3, 2.4, 2.6, 2.9, 3.1, 3.0, 3.3, 3.4], fault: 'Foundation looseness', fat: 2.9, c: [93, 91, 90, 86, 64, 70, 68, 72, 74] },
  { m: mm('MTR-E', 'Motor E', 4, 'rigid', 2900, 50), v: [1.9, 2.0, 2.1, 2.0, 2.2, 2.3, 2.1, 2.2, 2.2], fault: 'Normal', fat: 99, c: [92, 92, 90, 91, 90, 89, 91, 90, 91] },
  { m: mm('MTR-A', 'Motor A', 5.5, 'rigid', 1450, 50), v: [1.0, 1.1, 0.9, 1.2, 1.1, 1.0, 1.2, 1.1, 1.1], fault: 'Normal', fat: 99, c: [97, 96, 97, 95, 96, 97, 96, 96, 96] },
];

function mm(id: string, name: string, kw: number, base: Base, rpm: number, hz: number): MeasureMachine {
  return { id, name, kw, base, rpm, supplyHz: hz, customLimit: null };
}

const TIMES = ['09:40', '10:15', '14:02', '09:58', '13:30', '10:44', '09:20', '15:05', '09:40'];
const DURS = [134, 90, 120, 105, 150, 120, 110, 130, 134];
/** weekly from Monday 2026-10-05 (device time) */
const FIRST_DAY = Date.UTC(2026, 9, 5);

export function predictionFor(label: ClassName, confidence: number, jitter = 0): Prediction {
  const rest = CLASS_NAMES.filter((n) => n !== label);
  const left = 1 - confidence;
  const w = [0.6 + jitter, 0.3, 0.1];
  const probs = {} as Record<ClassName, number>;
  probs[label] = confidence;
  rest.forEach((n, i) => (probs[n] = (left * w[i]) / w.reduce((a, b) => a + b, 0)));
  return { label, confidence, probs };
}

export function buildHistory(): MachineHistory[] {
  return SEEDS.map((s) => ({
    machine: s.m,
    sessions: s.v.map((v, i): Session => {
      const date = new Date(FIRST_DAY + i * 7 * 86400000);
      const [hh, mi] = TIMES[i].split(':').map(Number);
      date.setUTCHours(hh - 7, mi); // shown as Thailand time (UTC+7)
      const label: ClassName = v >= s.fat ? s.fault : 'Normal';
      return {
        machineId: s.m.id,
        at: date.toISOString(),
        durationSec: DURS[i],
        rms: v,
        cnn: predictionFor(label, s.c[i] / 100),
        by: i % 3 === 2 ? 'Engineer 2' : 'Engineer 1',
      };
    }),
  }));
}

// ---------- live signal ----------
const SPEC_STEP = 0.5;
const SPEC_MAX = 200;

/** Shape of the demo signal for each axis relative to the strongest (Z). */
const AXIS_SHARE = { x: 0.67, y: 0.41, z: 1 };

/** Made-up 6-axis summary consistent with the velocity at the running speed f1 (Hz). */
function mockMotion(rms: AxisValues, f1: number, rand: () => number): LiveMotion {
  const w = 2 * Math.PI * f1;
  const axis = (pp: number, r: number): AxisMotion => {
    const skew = 0.9 + rand() * 0.2;
    return { pos: (pp / 2) * skew, neg: (pp / 2) * (2 - skew), pp, rms: r };
  };
  const lin = (k: 'x' | 'y' | 'z') => axis(((2 * Math.SQRT2 * rms[k]) / w) * 1000, rms[k]);
  const rate = { x: rms.z * 0.6, y: rms.x * 0.9, z: rms.y * 0.3 }; // °/s: rocking mostly about Y
  const ang = (k: 'x' | 'y' | 'z') => axis((2 * Math.SQRT2 * rate[k]) / w, rate[k]);
  return {
    linear: { x: lin('x'), y: lin('y'), z: lin('z') },
    angular: { x: ang('x'), y: ang('y'), z: ang('z') },
    rateHz: 980 + Math.round(rand() * 15),
    gyroClipping: false,
  };
}

export function liveFrame(setup: MachineSetup, level: number, elapsedSec: number, rand: () => number, fault: ClassName, at: string, gyro = false): LiveFrame {
  const f1 = setup.rpm ? setup.rpm / 60 : 15;
  const f2 = f1 * 2;
  const f50 = setup.supplyHz ? setup.supplyHz * 2 : null;
  const rms: AxisValues = { x: level * AXIS_SHARE.x, y: level * AXIS_SHARE.y, z: level };
  const share = { one: 0.9, two: 0.06, line: f50 ? 0.04 : 0 };
  const amp = (r: number, p: number) => r * Math.sqrt(2 * p);

  // 3 s at 100 points/s
  const N = 300;
  const t = Array.from({ length: N }, (_, i) => elapsedSec - 3 + (i * 3) / N);
  const wave = (r: number) =>
    t.map((tt) => {
      const a1 = amp(r, share.one) * Math.sin(2 * Math.PI * f1 * tt);
      const a2 = amp(r, share.two) * Math.sin(2 * Math.PI * f2 * tt + 0.7);
      const a3 = f50 ? amp(r, share.line) * Math.sin(2 * Math.PI * f50 * tt + 1.3) : 0;
      return a1 + a2 + a3 + (rand() - 0.5) * r * 0.08;
    });

  const hz = Array.from({ length: SPEC_MAX / SPEC_STEP + 1 }, (_, i) => i * SPEC_STEP);
  const peak = (r: number, p: number) => amp(r, p) * 0.9;
  const spec = (r: number) =>
    hz.map((h) => {
      const bump = (c: number, a: number) => a * Math.exp(-(((h - c) / 0.9) ** 2));
      return 0.03 + rand() * 0.04 + bump(f1, peak(r, share.one)) + bump(f2, peak(r, share.two)) + (f50 ? bump(f50, peak(r, share.line)) : 0);
    });

  const peaks: MotorPeak[] = [
    { label: '1× shaft speed', hz: f1, x: peak(rms.x, share.one), y: peak(rms.y, share.one), z: peak(rms.z, share.one) },
    { label: '2× shaft speed', hz: f2, x: peak(rms.x, share.two), y: peak(rms.y, share.two), z: peak(rms.z, share.two) },
  ];
  if (f50) peaks.push({ label: '2× line frequency', hz: f50, x: peak(rms.x, share.line), y: peak(rms.y, share.line), z: peak(rms.z, share.line) });

  const conf = 0.8 + rand() * 0.1;
  // displacement p-p (µm) of a sine at f1 with this velocity RMS (mm/s)
  const dpp = (r: number) => ((2 * Math.SQRT2 * r) / (2 * Math.PI * f1)) * 1000;
  return {
    elapsedSec,
    rms,
    displacement: { x: dpp(rms.x), y: dpp(rms.y), z: dpp(rms.z) },
    level,
    min20: level * 0.91,
    mean20: level * 0.98,
    max20: level * 1.06,
    peakAccel: level * 1.85,
    readErrorPct: 0.3,
    clipping: false,
    waveform: { t, x: wave(rms.x), y: wave(rms.y), z: wave(rms.z) },
    spectrum: { hz, x: spec(rms.x), y: spec(rms.y), z: spec(rms.z) },
    peaks,
    cnn: predictionFor(fault, conf + 0.04),
    xgb: predictionFor(fault, conf - 0.02),
    motion: gyro ? mockMotion(rms, f1, rand) : null,
    at,
  };
}

// ---------- the mock API ----------
const COLLECT_SEED: CollectFile[] = [
  { sampleId: 1, filename: 'normal_mtrA_01.csv', label: 'NORMAL', machineName: 'Motor A', durationSec: 60, rows: 59812, sizeMb: 1.9, at: '2026-11-29T07:20:00Z' },
  { sampleId: 2, filename: 'unbal_mtrC_50g.csv', label: 'UNBALANCE', machineName: 'Motor C', durationSec: 60, rows: 59790, sizeMb: 1.9, at: '2026-11-29T07:05:00Z' },
  { sampleId: 3, filename: 'loose_mtrB_bolt.csv', label: 'LOOSENESS', machineName: 'Motor B', durationSec: 30, rows: 29904, sizeMb: 0.9, at: '2026-11-28T09:41:00Z' },
  { sampleId: 4, filename: 'normal_mtrE_01.csv', label: 'NORMAL', machineName: 'Motor E', durationSec: 60, rows: 59811, sizeMb: 1.9, at: '2026-11-28T03:12:00Z' },
];
const COUNT_SEED: Record<CollectLabel, number> = { NORMAL: 14, UNBALANCE: 9, LOOSENESS: 6, OTHERS: 3 };

/** A made-up vibration at a 25 Hz running speed; `sampleId` varies the size so recordings look different. */
function mockPreview({ sampleId, durationSec }: CollectFile): CollectPreview {
  const rand = rng(sampleId);
  const amp = { x: 2 + (sampleId % 3), y: 1.2, z: 0.7 };
  // like the device: (minimum, maximum) pairs spread over the whole recording
  const t = Array.from({ length: 1200 }, (_, i) => ((durationSec - 1) * i) / 1200); // 0.5 s trimmed at each end
  const hz = Array.from({ length: 201 }, (_, i) => i);
  const wave = (a: number) => t.map((_, i) => (i % 2 ? 1 : -1) * a * (1 + rand() * 0.3));
  const spec = (a: number) => hz.map((f) => (f === 25 ? a : f === 50 ? 0.3 * a : rand() * 0.05));
  const time = { t, x: wave(amp.x), y: wave(amp.y), z: wave(amp.z) };
  const statsOf = (v: number[]) => ({
    min: Math.min(...v),
    max: Math.max(...v),
    mean: v.reduce((a, b) => a + b, 0) / v.length,
    rms: Math.sqrt(v.reduce((a, b) => a + b * b, 0) / v.length),
  });
  return {
    stats: { x: statsOf(time.x), y: statsOf(time.y), z: statsOf(time.z) },
    time,
    spectrum: { hz, x: spec(amp.x), y: spec(amp.y), z: spec(amp.z) },
  };
}

const HS_DEFAULT: HsConfig = { a: { volts: 1, value: 0 }, b: { volts: 5, value: 20 } };

export interface MockMeasureOptions {
  /** wall-clock ms between live frames */
  liveIntervalMs?: number;
  /** collection seconds simulated per 300 ms tick (demo speed) */
  collectSpeed?: number;
  /** 'super_admin' lets the demo user see the training-data screen */
  role?: Profile['role'];
}

export function createMockMeasureApi(opts: MockMeasureOptions = {}): MeasureApi {
  const { liveIntervalMs = 1000, collectSpeed = 6, role = 'super_admin' } = opts;
  const history = buildHistory();
  let hsConfig: HsConfig = HS_DEFAULT;
  let hsConfigured = false;
  let hsId = 0;
  const hsReadings: HsReading[] = [];
  /** the reading with the machine's latest saved main-sensor session, as the device pairs them */
  const withMain = (r: HsReading): HsReading => {
    const last = history.find((h) => h.machine.id === r.machine_id)?.sessions.at(-1);
    if (!last) return r;
    return { ...r, main: { at: last.at, rms: last.rms, diff_pct: r.mean_mms > 0 ? ((last.rms - r.mean_mms) / r.mean_mms) * 100 : null } };
  };
  const collect: CollectOverview = { files: [...COLLECT_SEED], counts: { ...COUNT_SEED } };
  const net: NetworkOverview = {
    ssid: 'Factory-Line2',
    signal: 'Good signal',
    ip: '192.168.1.42',
    host: 'vimpac.local',
    remote: { connected: true, via: 'vimpac.site · Cloudflare Tunnel' },
    hotspot: { ssid: 'Vimpac', on: false, ip: '10.42.0.1' },
    saved: [
      { ssid: 'Factory-Line2', active: true, lastUsed: null },
      { ssid: 'Lab-KMITL', active: false, lastUsed: 'Nov 27' },
      { ssid: 'iPhone-Hotspot', active: false, lastUsed: 'Nov 20' },
    ],
  };
  const delay = <T,>(v: T) => new Promise<T>((r) => setTimeout(() => r(structuredClone(v)), 30));
  let ownPassword = 'demo1234';
  let accounts: Account[] = [
    { id: 1, username: 'Engineer 1', role, createdAt: '2026-11-01T02:00:00Z', isSelf: true },
    { id: 2, username: 'operator', role: 'user', createdAt: '2026-11-20T04:30:00Z', isSelf: false },
  ];
  const audit: AuditItem[] = [];
  let nextAccount = 3;
  const log = (action: string, target: string, detail: string | null = null) => {
    audit.unshift({ id: audit.length + 1, at: new Date().toISOString(), timeSynced: true, username: 'Engineer 1', action, target, detail });
  };
  const needAdmin = () => {
    if (role !== 'super_admin') throw new ApiError('http', 403, 'Super admin only', 'forbidden');
  };
  const other = (id: number) => {
    needAdmin();
    const a = accounts.find((x) => x.id === id);
    if (!a) throw new ApiError('http', 404, 'user not found', 'not_found');
    if (a.isSelf) throw new ApiError('http', 409, 'you cannot change your own account here', 'own_account');
    return a;
  };

  return {
    mode: 'mock',
    profile: () => delay<Profile>({ displayName: 'Engineer 1', initials: 'E1', role }),
    deviceCard: () =>
      delay<DeviceCard>({ name: 'VIMPAC-01', sensorOk: true, sensorText: 'MPU-6050 sensor ready', wifi: net.ssid ?? '—', ip: net.ip }),
    history: () => delay(history),
    saveSession: async (s) => {
      history.find((h) => h.machine.id === s.machineId)?.sessions.push(s);
    },
    registerMachine: async (setup) => {
      // upsert, like the device
      const machine = { id: setup.id, name: setup.name, kw: setup.kw, base: setup.base, rpm: setup.rpm, supplyHz: setup.supplyHz, customLimit: setup.customLimit };
      const known = history.find((h) => h.machine.id === setup.id);
      if (known) known.machine = machine;
      else history.push({ machine, sessions: [] });
    },
    deleteHistoryDay: async (machineId, day) => {
      const h = history.find((x) => x.machine.id === machineId);
      if (!h) throw new ApiError('http', 404, 'machine not found', 'not_found');
      // like the device: a super admin deletes the whole day, anyone else only what they saved
      const onDay = h.sessions.filter((s) => dayKey(s.at) === day);
      const gone = onDay.filter((s) => role === 'super_admin' || s.by === 'Engineer 1');
      h.sessions = h.sessions.filter((s) => !gone.includes(s));
      const r = { deleted: gone.length, kept: onDay.length - gone.length };
      log('measure.sessions_delete_day', machineId, `date=${day} deleted=${r.deleted} kept=${r.kept}`);
      return r;
    },
    startLive(setup, onFrame, _onError, opts = {}): LiveHandle {
      if (opts.gyro && role !== 'super_admin') throw new ApiError('http', 403, 'The 6-axis view is for super admins only.', 'forbidden');
      let cur = setup;
      let running = true;
      const rand = rng(7);
      const seedLevel = history.find((h) => h.machine.id === setup.id)?.sessions.at(-1)?.rms ?? 1.5;
      let elapsed = 0;
      const limitFault: ClassName = seedLevel >= 2.8 ? 'Unbalance' : 'Normal';
      const levels: number[] = [];
      const tick = () => {
        elapsed += 1;
        const level = seedLevel * (0.95 + rand() * 0.1);
        levels.push(level);
        onFrame(liveFrame(cur, level, elapsed, rand, limitFault, new Date().toISOString(), opts.gyro));
      };
      tick();
      const timer = setInterval(tick, liveIntervalMs);
      return {
        cancel: () => {
          running = false;
          clearInterval(timer);
        },
        update: async (rpm, supplyHz) => {
          if (!running) throw new ApiError('http', 409, 'Live measurement is not running. Start again.', 'not_running');
          cur = { ...cur, rpm, supplyHz };
        },
        finish: () => {
          running = false;
          clearInterval(timer);
          const rms = levels.length ? levels.reduce((a, b) => a + b, 0) / levels.length : seedLevel;
          return {
            machineId: setup.id,
            at: new Date().toISOString(),
            durationSec: Math.max(1, elapsed),
            rms,
            cnn: predictionFor(limitFault, 0.87),
            by: 'Engineer 1',
          };
        },
      };
    },
    collectOverview: () => delay(collect),
    collectPreview: (f) => delay(mockPreview(f)),
    deleteRecording: async (f) => {
      const i = collect.files.findIndex((x) => x.filename === f.filename && x.sampleId === f.sampleId);
      if (i < 0) throw new ApiError('http', 404, 'recording not found', 'not_found');
      collect.counts[collect.files[i].label] -= 1;
      collect.files.splice(i, 1);
    },
    collectMachines: async () => history.map((h) => ({ id: h.machine.id, name: h.machine.name })),
    collectArchiveUrl: null,
    hsConfig: async () => {
      if (role !== 'super_admin') throw new ApiError('http', 403, 'Super admin only', 'forbidden');
      return hsConfig;
    },
    saveHsConfig: async (cfg) => {
      if (role !== 'super_admin') throw new ApiError('http', 403, 'Super admin only', 'forbidden');
      if (cfg.a.volts === cfg.b.volts || cfg.a.value === cfg.b.value) throw new ApiError('http', 422, 'invalid request: the two points must differ', 'validation_error');
      hsConfig = cfg;
      hsConfigured = true;
      log('calibration.hs_config', 'hs');
      return cfg;
    },
    hsReadings: async () => {
      if (role !== 'super_admin') throw new ApiError('http', 403, 'Super admin only', 'forbidden');
      return hsReadings.map((r) => withMain(r));
    },
    deleteHsReading: async (id) => {
      if (role !== 'super_admin') throw new ApiError('http', 403, 'Super admin only', 'forbidden');
      const i = hsReadings.findIndex((r) => r.id === id);
      if (i < 0) throw new ApiError('http', 404, 'reading not found', 'not_found');
      hsReadings.splice(i, 1);
      log('calibration.hs_delete', String(id));
    },
    startHs(setup, onState, onError) {
      if (role !== 'super_admin') {
        onError(new ApiError('http', 403, 'Calibration is for super admins only.', 'forbidden'));
        return { cancel: () => undefined };
      }
      const rand = rng(11);
      let elapsed = 0;
      const liveHistory: number[] = [];
      const tick = (): void => {
        elapsed = setup.durationSec === null ? elapsed + 1 : Math.min(setup.durationSec, elapsed + collectSpeed);
        const value = 4.2 + (rand() - 0.5) * 0.1;
        const base = { message: null, config: hsConfig, configured: hsConfigured };
        const progress = { elapsed_s: elapsed, duration_s: setup.durationSec, samples: Math.round(elapsed * 10) };
        const current = { volts: value / 4, value };
        liveHistory.push(value);
        if (liveHistory.length > 60) liveHistory.shift();
        const last = liveHistory.slice(-20);
        const live = { now: value, min20: Math.min(...last), mean20: last.reduce((a, b) => a + b, 0) / last.length, max20: Math.max(...last), history: [...liveHistory] };
        if (setup.durationSec === null || elapsed < setup.durationSec) return onState({ ...base, state: 'running', progress, current, live, result: null });
        clearInterval(timer);
        const reading: HsReading = {
          id: ++hsId,
          at: new Date().toISOString(),
          time_synced: true,
          machine_id: setup.machineId,
          point: setup.point,
          duration_s: setup.durationSec ?? 0,
          samples: progress.samples,
          mean_mms: 4.2,
          min_mms: 4.15,
          max_mms: 4.26,
          out_of_range: false,
          by: 'demo',
          main: null,
        };
        hsReadings.unshift(reading);
        log('calibration.hs_start', setup.machineId ?? 'hs');
        const { id, mean_mms, min_mms, max_mms, samples, duration_s } = reading;
        onState({ ...base, state: 'done', progress, current, live, result: { id, mean_mms, min_mms, max_mms, samples, duration_s, volts_mean: 1.05, out_of_range: false } });
      };
      const timer = setInterval(tick, liveIntervalMs);
      tick();
      return { cancel: () => clearInterval(timer) };
    },
    startCollect(cfg: CollectConfig, cb): CollectHandle {
      if (role !== 'super_admin') throw new ApiError('http', 403, 'Super admin only');
      let done = 0;
      let timer: ReturnType<typeof setInterval> | undefined;
      cb.onState('calibrating');
      const ready = setTimeout(() => cb.onState('waiting'), 50);
      return {
        record: async () => {
          cb.onState('recording');
          timer = setInterval(() => {
            done = Math.min(cfg.durationSec, done + collectSpeed);
            cb.onProgress({ doneSec: done, totalSec: cfg.durationSec, mb: (done / 60) * 1.9 });
            if (done >= cfg.durationSec) {
              clearInterval(timer);
              if (cfg.noise) return cb.onDone(null);
              const name = history.find((h) => h.machine.id === cfg.machineId)?.machine.name ?? cfg.machineId;
              const file: CollectFile = {
                sampleId: Date.now(),
                filename: cfg.filename.toLowerCase().endsWith('.csv') ? cfg.filename : `${cfg.filename}.csv`,
                label: cfg.label,
                machineName: name,
                durationSec: cfg.durationSec,
                rows: cfg.durationSec * 997,
                sizeMb: Math.round((cfg.durationSec / 60) * 19) / 10,
                at: new Date().toISOString(),
              };
              collect.files.unshift(file);
              collect.counts[cfg.label] += 1;
              cb.onDone(file);
            }
          }, 300);
        },
        cancel: () => {
          clearTimeout(ready);
          if (timer) clearInterval(timer);
        },
      };
    },
    network: () => delay(net),
    connectWifi: async (ssid, password) => {
      if (!ssid.trim() || !password) throw new ApiError('http', 400, 'Enter the Wi-Fi name and password', 'invalid');
      net.saved.forEach((s) => (s.active = false));
      const found = net.saved.find((s) => s.ssid === ssid);
      if (found) found.active = true;
      else net.saved.unshift({ ssid, active: true, lastUsed: null });
      net.ssid = ssid;
    },
    connectSaved: async (ssid) => {
      net.saved.forEach((s) => (s.active = s.ssid === ssid));
      net.ssid = ssid;
    },
    setHotspot: async (on) => {
      net.hotspot.on = on;
    },
    deviceDetails: () => delay<DeviceDetails>({ deviceId: 'VIMPAC-01', sensorModel: 'MPU6050', sensorOk: true, timeSynced: true }),
    changePassword: async (current, next) => {
      if (current !== ownPassword) throw new ApiError('http', 403, 'current password is wrong', 'wrong_password');
      ownPassword = next;
      log('auth.change_password', 'Engineer 1');
    },
    accounts: async () => {
      needAdmin();
      return delay(accounts);
    },
    createAccount: async (username, _password, newRole) => {
      needAdmin();
      const name = username.trim().toLowerCase();
      if (accounts.some((a) => a.username === name)) throw new ApiError('http', 409, 'username already exists', 'conflict');
      accounts.push({ id: nextAccount++, username: name, role: newRole, createdAt: new Date().toISOString(), isSelf: false });
      log('users.create', name, `role=${newRole}`);
    },
    setAccountRole: async (id, newRole) => {
      const a = other(id);
      a.role = newRole;
      log('users.set_role', a.username, `role=${newRole}`);
    },
    resetPassword: async (id) => {
      log('users.set_password', other(id).username);
    },
    deleteAccount: async (id) => {
      const a = other(id);
      accounts = accounts.filter((x) => x.id !== id);
      log('users.delete', a.username);
    },
    auditLog: async () => {
      needAdmin();
      return delay(audit);
    },
  };
}
