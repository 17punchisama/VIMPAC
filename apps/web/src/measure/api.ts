import { api as deviceApi, apiMode } from '../api';
import { ApiError } from '../api/client';
import { createMockMeasureApi } from './mock';
import type {
  CollectConfig,
  CollectFile,
  CollectHandle,
  CollectOverview,
  DeviceCard,
  LiveFrame,
  LiveHandle,
  MachineHistory,
  MachineSetup,
  NetworkOverview,
  Profile,
  Session,
} from './types';

export interface CollectProgress {
  doneSec: number;
  totalSec: number;
  mb: number;
}

/**
 * What the design screens need from the device. The contract (contracts/openapi.yaml) does not have these
 * endpoints yet: see docs/requests.md. Until it does, `real` mode reports "not available" instead of inventing data.
 */
export interface MeasureApi {
  mode: 'mock' | 'real';
  profile(): Promise<Profile>;
  deviceCard(): Promise<DeviceCard>;
  history(): Promise<MachineHistory[]>;
  saveSession(s: Session): Promise<void>;
  registerMachine(setup: MachineSetup): Promise<void>;
  startLive(setup: MachineSetup, onFrame: (f: LiveFrame) => void): LiveHandle;
  collectOverview(): Promise<CollectOverview>;
  startCollect(cfg: CollectConfig, onProgress: (p: CollectProgress) => void, onDone: (f: CollectFile) => void): CollectHandle;
  network(): Promise<NetworkOverview>;
  connectWifi(ssid: string, password: string): Promise<void>;
  connectSaved(ssid: string): Promise<void>;
  setHotspot(on: boolean): Promise<void>;
}

export const NOT_AVAILABLE_CODE = 'not_implemented';
const unavailable = () => new ApiError('http', 501, 'อุปกรณ์เครื่องนี้ยังไม่มี API ส่วนนี้ (ดู docs/requests.md)', NOT_AVAILABLE_CODE);
const reject = <T,>() => Promise.reject<T>(unavailable());

/** Only what the contract already has is real: device and network status. */
export const realMeasureApi: MeasureApi = {
  mode: 'real',
  profile: async () => {
    const me = await deviceApi.me();
    return { displayName: me.username, initials: me.username.slice(0, 2).toUpperCase(), role: 'user' };
  },
  deviceCard: async () => {
    const [st, net] = await Promise.all([deviceApi.deviceStatus(), deviceApi.networkStatus()]);
    return {
      name: 'VIMPAC',
      sensorOk: st.sensor_ok,
      sensorText: st.sensor_ok ? 'เซ็นเซอร์ MPU-6050 พร้อม' : 'เซ็นเซอร์มีปัญหา',
      wifi: net.ssid ?? '—',
      ip: '—',
    };
  },
  history: reject,
  saveSession: reject,
  registerMachine: reject,
  startLive: () => {
    throw unavailable();
  },
  collectOverview: reject,
  startCollect: () => {
    throw unavailable();
  },
  network: async () => {
    const n = await deviceApi.networkStatus();
    return {
      ssid: n.ssid,
      signal: n.wifi_connected ? 'เชื่อมต่อแล้ว' : 'ไม่ได้เชื่อมต่อ',
      ip: '—',
      host: '—',
      remote: { connected: n.remote_connected, via: 'Cloudflare Tunnel' },
      hotspot: { ssid: '—', on: false, ip: '—' },
      saved: [],
    };
  },
  connectWifi: reject,
  connectSaved: reject,
  setHotspot: reject,
};

export const measureApi: MeasureApi = apiMode === 'mock' ? createMockMeasureApi() : realMeasureApi;
