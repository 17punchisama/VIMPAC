import { api as deviceApi, apiMode } from '../api';
import { ApiError } from '../api/client';
import { request } from '../api/real';
import { createMockMeasureApi } from './mock';
import type {
  Account,
  AuditItem,
  CollectConfig,
  CollectFile,
  CollectHandle,
  CollectLabel,
  CollectRunState,
  CollectOverview,
  CollectPreview,
  DeviceCard,
  DeviceDetails,
  HsConfig,
  HsHandle,
  HsReading,
  HsSetup,
  HsState,
  LiveFrame,
  LiveHandle,
  LiveOptions,
  MachineHistory,
  MachineSetup,
  NetworkOverview,
  Prediction,
  Profile,
  Session,
} from './types';

export interface CollectProgress {
  doneSec: number;
  totalSec: number;
  mb: number;
}

export interface CollectCallbacks {
  onState(s: CollectRunState): void;
  onProgress(p: CollectProgress): void;
  onDone(f: CollectFile | null): void;
  onError(e: ApiError): void;
}

export interface CollectMachine {
  id: string;
  name: string;
}

/** What the design screens need from the device. `real` talks to /api/v1 (contracts/openapi.yaml), `mock` is a demo. */
export interface MeasureApi {
  mode: 'mock' | 'real';
  profile(): Promise<Profile>;
  deviceCard(): Promise<DeviceCard>;
  history(): Promise<MachineHistory[]>;
  saveSession(s: Session): Promise<void>;
  registerMachine(setup: MachineSetup): Promise<void>;
  /** Delete one machine's measurements of one day (YYYY-MM-DD, UTC+7): super_admin all of them, others only their own. */
  deleteHistoryDay(machineId: string, day: string): Promise<{ deleted: number; kept: number }>;
  startLive(setup: MachineSetup, onFrame: (f: LiveFrame) => void, onError?: (e: ApiError) => void, opts?: LiveOptions): LiveHandle;
  collectMachines(): Promise<CollectMachine[]>;
  collectOverview(): Promise<CollectOverview>;
  collectPreview(file: CollectFile): Promise<CollectPreview>;
  deleteRecording(file: CollectFile): Promise<void>;
  startCollect(cfg: CollectConfig, cb: CollectCallbacks): CollectHandle;
  /** URL of the zip with every recording, or null when the mode cannot download. */
  collectArchiveUrl: string | null;
  /** Reference sensor (HS-421T through an ADS1115), super_admin only. */
  hsConfig(): Promise<HsConfig>;
  saveHsConfig(cfg: HsConfig): Promise<HsConfig>;
  /** Record it for a set time; `onState` gets every poll (about once a second) until the recording is done, cancel() or an error. The result is stored by the device. */
  startHs(setup: HsSetup, onState: (s: HsState) => void, onError: (e: ApiError) => void): HsHandle;
  /** Stored recordings, newest first, each with the main sensor's latest session of the same machine. */
  hsReadings(): Promise<HsReading[]>;
  deleteHsReading(id: number): Promise<void>;
  network(): Promise<NetworkOverview>;
  connectWifi(ssid: string, password: string): Promise<void>;
  connectSaved(ssid: string): Promise<void>;
  setHotspot(on: boolean): Promise<void>;
  deviceDetails(): Promise<DeviceDetails>;
  changePassword(current: string, next: string): Promise<void>;
  /** Everything below is for super_admin only. */
  accounts(): Promise<Account[]>;
  createAccount(username: string, password: string, role: Profile['role']): Promise<void>;
  setAccountRole(id: number, role: Profile['role']): Promise<void>;
  resetPassword(id: number, password: string): Promise<void>;
  deleteAccount(id: number): Promise<void>;
  auditLog(): Promise<AuditItem[]>;
}

export const NOT_AVAILABLE_CODE = 'not_implemented';

interface HistoryDto {
  machine: { id: string; name: string; kw: number; base: 'rigid' | 'flex'; rpm: number | null; supply_hz: number | null; custom_limit: number | null };
  sessions: { machine_id: string; at: string; duration_s: number; rms: number; cnn: Prediction | null; by: string }[];
}

interface OverviewDto {
  ssid: string | null;
  connected: boolean;
  signal: number | null;
  ip: string | null;
  hostname: string | null;
  remote_connected: boolean;
  hotspot: { ssid: string | null; on: boolean; ip: string | null };
  saved: { ssid: string; active: boolean; last_used: number | null }[];
}

const thaiShort = (unix: number | null) =>
  unix ? new Date(unix * 1000).toLocaleDateString('th-TH', { day: 'numeric', month: 'short', timeZone: 'Asia/Bangkok' }) : null;

const toOverview = (n: OverviewDto): NetworkOverview => ({
  ssid: n.ssid,
  signal: n.connected ? (n.signal !== null ? `Signal ${n.signal}%` : 'Connected') : 'Not connected',
  ip: n.ip ?? '—',
  host: n.hostname ? `${n.hostname}.local` : '—',
  remote: { connected: n.remote_connected, via: 'Cloudflare Tunnel' },
  hotspot: { ssid: n.hotspot.ssid ?? '—', on: n.hotspot.on, ip: n.hotspot.ip ?? '—' },
  saved: n.saved.map((x) => ({ ssid: x.ssid, active: x.active, lastUsed: thaiShort(x.last_used) })),
});

const LIVE_ERRORS: Record<string, string> = {
  sensor_unavailable: 'Cannot read the sensor. Check the I2C wiring and the MPU-6050 connection.',
  sensor_busy: 'The sensor is busy collecting training data. Wait for the recording to finish.',
  internal: 'Could not read the signal. Please try again.',
  forbidden: 'The 6-axis view is for super admins only.',
  not_running: 'Live measurement is not running. Start again.',
};

const HS_ERRORS: Record<string, string> = {
  hs_unavailable: 'Cannot read the reference sensor. Check the ADS1115 wiring (VDD, GND, SDA, SCL, ADDR to GND) and that I2C is enabled.',
  hs_bad_config: 'The sensor mapping is not valid. Check the two points.',
  hs_no_data: 'No readings were collected. Try again.',
  not_found: 'That machine is not registered.',
  internal: 'Could not read the reference sensor. Please try again.',
  forbidden: 'Calibration is for super admins only.',
};

const POLL_MS = 1000;

function realStartHs(setup: HsSetup, onState: (s: HsState) => void, onError: (e: ApiError) => void): HsHandle {
  let over = false;
  let timer: ReturnType<typeof setInterval> | undefined;
  const stopPolling = () => {
    over = true;
    if (timer) clearInterval(timer);
  };
  const fail = (e: unknown) => {
    stopPolling();
    const err = e instanceof ApiError ? e : new ApiError('network', 0, String(e));
    onError(new ApiError(err.kind, err.status, HS_ERRORS[err.code ?? ''] ?? err.message, err.code));
  };
  const poll = async () => {
    try {
      const st = await request<HsState>('GET', '/calibration/hs/frame');
      if (over) return;
      if (st.state === 'error') return fail(new ApiError('http', 503, '', st.message ?? 'internal'));
      if (st.state === 'done') {
        stopPolling();
        return onState(st);
      }
      if (st.state === 'idle') return fail(new ApiError('http', 409, 'Reading the reference sensor has stopped. Start again.', 'idle'));
      onState(st);
    } catch (e) {
      fail(e);
    }
  };
  request('POST', '/calibration/hs/start', { duration_s: setup.durationSec, point: setup.point, machine_id: setup.machineId })
    .then(() => {
      if (!over) timer = setInterval(() => void poll(), POLL_MS);
    })
    .catch(fail);
  return {
    cancel: () => {
      const running = !over;
      stopPolling();
      if (running) request('POST', '/calibration/hs/stop').catch(() => undefined);
    },
  };
}

function realStartLive(setup: MachineSetup, onFrame: (f: LiveFrame) => void, onError?: (e: ApiError) => void, opts: LiveOptions = {}): LiveHandle {
  let over = false;
  let timer: ReturnType<typeof setInterval> | undefined;
  const levels: number[] = [];
  let lastCnn: Prediction | null = null;
  let elapsed = 0;
  const stopPolling = () => {
    over = true;
    if (timer) clearInterval(timer);
  };
  const fail = (e: unknown) => {
    stopPolling();
    const err = e instanceof ApiError ? e : new ApiError('network', 0, String(e));
    onError?.(new ApiError(err.kind, err.status, LIVE_ERRORS[err.code ?? ''] ?? err.message, err.code));
  };
  const poll = async () => {
    try {
      const st = await request<{ state: string; message: string | null; frame: LiveFrame | null }>('GET', '/measure/live/frame');
      if (over) return;
      if (st.state === 'error') return fail(new ApiError('http', 503, '', st.message ?? 'internal'));
      if (st.state === 'idle') return fail(new ApiError('http', 409, 'Live measurement has stopped. Start again.', 'idle'));
      if (st.frame) {
        elapsed = st.frame.elapsedSec;
        levels.push(st.frame.level);
        if (st.frame.cnn) lastCnn = st.frame.cnn;
        onFrame(st.frame);
      }
    } catch (e) {
      fail(e);
    }
  };
  request('POST', '/measure/live/start', { rpm: setup.rpm, supply_hz: setup.supplyHz, ...(opts.gyro ? { gyro: true } : {}) })
    .then(() => {
      if (!over) timer = setInterval(() => void poll(), POLL_MS);
    })
    .catch(fail);
  const release = () => {
    const running = !over;
    stopPolling();
    if (running || levels.length) request('POST', '/measure/live/stop').catch(() => undefined);
  };
  return {
    cancel: release,
    update: async (rpm, supplyHz) => {
      try {
        await request('POST', '/measure/live/setup', { rpm, supply_hz: supplyHz });
      } catch (e) {
        const err = e instanceof ApiError ? e : new ApiError('network', 0, String(e));
        throw new ApiError(err.kind, err.status, LIVE_ERRORS[err.code ?? ''] ?? err.message, err.code);
      }
    },
    finish: () => {
      release();
      const rms = levels.length ? levels.reduce((a, b) => a + b, 0) / levels.length : 0;
      return { machineId: setup.id, at: new Date().toISOString(), durationSec: Math.max(1, Math.round(elapsed)), rms, cnn: lastCnn, by: '' };
    },
  };
}

export const realMeasureApi: MeasureApi = {
  mode: 'real',
  profile: async () => {
    const me = await deviceApi.me();
    return { displayName: me.username, initials: me.username.slice(0, 2).toUpperCase(), role: me.role === 'super_admin' ? 'super_admin' : 'user' };
  },
  deviceCard: async () => {
    const [st, net] = await Promise.all([deviceApi.deviceStatus(), request<OverviewDto>('GET', '/network/overview')]);
    return {
      name: net.hostname ?? 'VIMPAC',
      sensorOk: st.sensor_ok,
      sensorText: st.sensor_ok ? 'MPU-6050 sensor ready' : 'Sensor problem',
      wifi: net.ssid ?? '—',
      ip: net.ip ?? '—',
    };
  },
  history: async () => {
    const h = await request<HistoryDto[]>('GET', '/measure/history');
    return h.map(({ machine: m, sessions }) => ({
      machine: { id: m.id, name: m.name, kw: m.kw, base: m.base, rpm: m.rpm, supplyHz: m.supply_hz, customLimit: m.custom_limit },
      sessions: sessions.map((s) => ({ machineId: s.machine_id, at: s.at, durationSec: s.duration_s, rms: s.rms, cnn: s.cnn, by: s.by })),
    }));
  },
  saveSession: (s) =>
    request('POST', '/measure/sessions', { machine_id: s.machineId, at: s.at, duration_s: s.durationSec, rms: s.rms, cnn: s.cnn, xgb: null }).then(() => undefined),
  registerMachine: (m) =>
    request('POST', '/measure/machines', { id: m.id, name: m.name, kw: m.kw, base: m.base, rpm: m.rpm, supply_hz: m.supplyHz, custom_limit: m.customLimit }).then(() => undefined),
  deleteHistoryDay: (machineId, day) =>
    request<{ deleted: number; kept: number }>('DELETE', `/measure/machines/${encodeURIComponent(machineId)}/sessions?date=${encodeURIComponent(day)}`),
  startLive: realStartLive,
  collectMachines: async () => (await realMeasureApi.history()).map((h) => ({ id: h.machine.id, name: h.machine.name })),
  collectOverview: async () => {
    const o = await request<{ recordings: RecordingDto[]; counts: Record<string, number> }>('GET', '/collect/recordings');
    const counts: Record<CollectLabel, number> = { NORMAL: 0, UNBALANCE: 0, LOOSENESS: 0, OTHERS: 0 };
    for (const [k, n] of Object.entries(o.counts)) counts[toLabel(k)] += n;
    return { files: o.recordings.map(toFile), counts };
  },
  collectPreview: (f) => request<CollectPreview>('GET', `${recordingPath(f)}/preview`),
  deleteRecording: (f) => request('DELETE', recordingPath(f)),
  collectArchiveUrl: '/api/v1/collect/archive.zip',
  startCollect: realStartCollect,
  hsConfig: () => request<HsConfig>('GET', '/calibration/hs/config'),
  saveHsConfig: (cfg) => request<HsConfig>('PUT', '/calibration/hs/config', cfg),
  startHs: realStartHs,
  hsReadings: () => request<HsReading[]>('GET', '/calibration/hs/readings'),
  deleteHsReading: (id) => request('DELETE', `/calibration/hs/readings/${id}`).then(() => undefined),
  network: async () => toOverview(await request<OverviewDto>('GET', '/network/overview')),
  connectWifi: (ssid, password) => request('POST', '/network/wifi/connect', { ssid, password }).then(() => undefined),
  connectSaved: (ssid) => request('POST', '/network/wifi/saved/connect', { ssid }).then(() => undefined),
  setHotspot: (on) => request('POST', '/network/hotspot', { on }).then(() => undefined),
  deviceDetails: async () => {
    const [d, st] = await Promise.all([deviceApi.device(), deviceApi.deviceStatus()]);
    return { deviceId: d.device_id || '—', sensorModel: d.sensor_model || '—', sensorOk: Boolean(st.sensor_ok), timeSynced: Boolean(st.time_synced) };
  },
  changePassword: (current, next) => request('PUT', '/auth/password', { current_password: current, new_password: next }),
  accounts: async () => {
    const [me, list] = await Promise.all([deviceApi.me(), request<UserDto[]>('GET', '/users')]);
    return list.map((u) => ({ id: u.id, username: u.username, role: u.role, createdAt: u.created_at, isSelf: u.id === me.id }));
  },
  createAccount: (username, password, role) => request('POST', '/users', { username, password, role }).then(() => undefined),
  setAccountRole: (id, role) => request('PUT', `/users/${id}/role`, { role }).then(() => undefined),
  resetPassword: (id, password) => request('PUT', `/users/${id}/password`, { password }),
  deleteAccount: (id) => request('DELETE', `/users/${id}`),
  auditLog: async () =>
    (await request<AuditDto[]>('GET', '/audit?limit=50')).map((a) => ({
      id: a.id,
      at: a.at,
      timeSynced: a.time_synced,
      username: a.username,
      action: a.action,
      target: a.target,
      detail: a.detail,
    })),
};

interface UserDto {
  id: number;
  username: string;
  role: Profile['role'];
  created_at: string;
}

interface AuditDto {
  id: number;
  at: string;
  time_synced: boolean;
  username: string | null;
  action: string;
  target: string | null;
  detail: string | null;
}

const recordingPath = (f: CollectFile) => `/collect/files/${encodeURIComponent(f.filename)}/recordings/${f.sampleId}`;

interface RecordingDto {
  filename: string;
  sample_id: number;
  label: string;
  machine?: string | null;
  duration_s: number;
  rows: number;
  size_bytes: number;
  recorded_at: string;
}

const toLabel = (raw: string): CollectLabel => {
  const u = raw.toUpperCase();
  return u === 'NORMAL' || u === 'UNBALANCE' || u === 'LOOSENESS' ? u : 'OTHERS';
};

const toFile = (r: RecordingDto): CollectFile => ({
  filename: r.filename,
  sampleId: r.sample_id,
  label: toLabel(r.label),
  machineName: r.machine || '—',
  durationSec: Math.round(r.duration_s),
  rows: r.rows,
  sizeMb: Math.round((r.size_bytes / 1e6) * 10) / 10,
  at: r.recorded_at,
});

const COLLECT_ERRORS: Record<string, string> = {
  sensor_unavailable: 'Cannot read the sensor. Check the I2C wiring and the MPU-6050 connection.',
  calibration_failed: 'The sensor moved or vibrated during setup. Turn the motor off, hold the sensor still and try again.',
  quality_rejected: 'Too many samples were missing, so this file was not saved. Try again.',
  cancelled: 'Recording cancelled',
  internal: 'Recording failed. Please try again.',
  collect_busy: 'Another recording is already running',
  insufficient_storage: 'The device is low on storage',
};
const collectError = (code: string | undefined, fallback: string) => COLLECT_ERRORS[code ?? ''] ?? fallback;

interface StatusDto {
  state: 'idle' | 'calibrating' | 'waiting' | 'recording' | 'saving' | 'done' | 'error';
  duration_s: number | null;
  elapsed_s: number;
  message: string | null;
  result: RecordingDto | null;
}
const MB_PER_SEC = (1000 * 33) / 1e6; // about 33 bytes per CSV row at 1 kHz

function realStartCollect(cfg: CollectConfig, cb: CollectCallbacks): CollectHandle {
  let timer: ReturnType<typeof setInterval> | undefined;
  let over = false;
  let last = '';
  const stop = () => {
    over = true;
    if (timer) clearInterval(timer);
  };
  const fail = (e: unknown) => {
    stop();
    const err = e instanceof ApiError ? e : new ApiError('network', 0, String(e));
    cb.onError(new ApiError(err.kind, err.status, collectError(err.code, err.message), err.code));
  };
  const poll = async () => {
    try {
      const st = await request<StatusDto>('GET', '/collect/status');
      if (over) return;
      if (st.state === 'error') return fail(new ApiError('http', 500, '', st.message ?? 'internal'));
      if (st.state === 'done') {
        stop();
        return cb.onDone(st.result ? toFile(st.result) : null);
      }
      if (st.state === 'idle') return fail(new ApiError('http', 500, '', 'cancelled'));
      if (st.state !== last) {
        last = st.state;
        cb.onState(st.state);
      }
      if (st.state === 'recording') {
        cb.onProgress({ doneSec: Math.floor(st.elapsed_s), totalSec: st.duration_s ?? cfg.durationSec, mb: st.elapsed_s * MB_PER_SEC });
      }
    } catch (e) {
      fail(e);
    }
  };
  request('POST', '/collect', {
    label: cfg.noise ? 'noise' : cfg.label.toLowerCase(),
    duration_s: cfg.durationSec,
    filename: cfg.filename,
    machine: cfg.machineName || undefined,
  })
    .then(() => {
      if (!over) timer = setInterval(() => void poll(), 500);
    })
    .catch(fail);
  return {
    record: () => request<void>('POST', '/collect/record').then(() => undefined),
    cancel: () => {
      const running = !over;
      stop();
      if (running) request('POST', '/collect/cancel').catch(() => undefined);
    },
  };
}

export const measureApi: MeasureApi = apiMode === 'mock' ? createMockMeasureApi() : realMeasureApi;
