import type {
  AnomalyScore,
  BaselineStatus,
  DetectorSettings,
  DeviceInfo,
  DeviceStatus,
  Event,
  EventFilters,
  LatestSignal,
  LiveFrame,
  Machine,
  MachineOverview,
  MachineSummary,
  ModelInfo,
  NetworkStatus,
  RawDownload,
  SensorConfig,
  User,
} from './types';

/** `network` = the device could not be reached (the client derives "offline" from this). */
export class ApiError extends Error {
  constructor(
    public kind: 'network' | 'http',
    public status: number,
    message: string,
    public code?: string,
    /** Seconds from the Retry-After header of a 429, when present and valid. */
    public retryAfterSec?: number,
  ) {
    super(message);
    this.name = 'ApiError';
  }
}

export interface ApiClient {
  login(username: string, password: string): Promise<void>;
  logout(): Promise<void>;
  me(): Promise<User>;
  listUsers(): Promise<User[]>;
  createUser(username: string, password: string): Promise<User>;
  deleteUser(id: number): Promise<void>;
  listMachines(): Promise<Machine[]>;
  machineSummary(): Promise<MachineSummary>;
  createMachine(name: string): Promise<Machine>;
  activateMachine(id: number): Promise<void>;
  machineOverview(id: number): Promise<MachineOverview>;
  device(): Promise<DeviceInfo>;
  deviceStatus(): Promise<DeviceStatus>;
  getSensorConfig(): Promise<SensorConfig>;
  putSensorConfig(cfg: SensorConfig): Promise<void>;
  latestSignal(): Promise<LatestSignal>;
  anomalyScores(machineId: number): Promise<AnomalyScore[]>;
  events(machineId: number, filters?: EventFilters): Promise<Event[]>;
  markFalseAlarm(machineId: number, eventId: number): Promise<void>;
  downloadRaw(machineId: number, eventId: number): Promise<RawDownload>;
  baselineStatus(machineId: number): Promise<BaselineStatus>;
  baselineStart(machineId: number): Promise<void>;
  baselineStop(machineId: number, cancel: boolean): Promise<void>;
  getDetector(machineId: number): Promise<DetectorSettings>;
  putDetector(machineId: number, s: DetectorSettings): Promise<void>;
  activeModel(): Promise<ModelInfo | null>;
  networkStatus(): Promise<NetworkStatus>;
}

export interface LiveConnection {
  close(): void;
}

export interface LiveSource {
  connect(onFrame: (f: LiveFrame) => void, onClose: () => void): LiveConnection;
}
