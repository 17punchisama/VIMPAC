import type { Base } from './iso';

export type ClassName = 'Normal' | 'Unbalance' | 'Foundation looseness' | 'Others';
export const CLASS_NAMES: ClassName[] = ['Unbalance', 'Foundation looseness', 'Normal', 'Others'];

export interface Prediction {
  label: ClassName;
  /** 0..1 */
  confidence: number;
  probs: Record<ClassName, number>;
}

export interface MeasureMachine {
  id: string;
  name: string;
  kw: number;
  base: Base;
  rpm: number | null;
  supplyHz: number | null;
  customLimit: number | null;
}

export interface Session {
  machineId: string;
  /** ISO timestamp (device time; see timeSynced) */
  at: string;
  durationSec: number;
  rms: number;
  /** null: measured without a model on the device */
  cnn: Prediction | null;
  by: string;
}

export interface MachineHistory {
  machine: MeasureMachine;
  sessions: Session[];
}

export interface Profile {
  displayName: string;
  initials: string;
  role: 'user' | 'super_admin';
}

export interface DeviceCard {
  name: string;
  sensorOk: boolean;
  sensorText: string;
  wifi: string;
  ip: string;
}

export interface MachineSetup {
  name: string;
  id: string;
  kw: number;
  base: Base;
  rpm: number | null;
  supplyHz: number | null;
  customLimit: number | null;
}

export interface AxisValues {
  x: number;
  y: number;
  z: number;
}

export interface MotorPeak {
  label: string;
  hz: number;
  x: number;
  y: number;
  z: number;
}

/** One axis of the 6-axis view: largest excursion each way (both >= 0), peak-to-peak and RMS of the rate. */
export interface AxisMotion {
  pos: number;
  neg: number;
  pp: number;
  rms: number;
}

export interface LiveMotion {
  /** displacement in µm; rms = velocity mm/s */
  linear: Record<'x' | 'y' | 'z', AxisMotion>;
  /** rotation about the axis in degrees; rms = angular rate °/s */
  angular: Record<'x' | 'y' | 'z', AxisMotion>;
  /** sample rate actually achieved while also reading the gyroscope */
  rateHz: number;
  gyroClipping: boolean;
}

export interface LiveFrame {
  elapsedSec: number;
  rms: AxisValues;
  /** peak-to-peak displacement over the last 3 s, µm */
  displacement: AxisValues;
  /** strongest axis RMS (mm/s) */
  level: number;
  min20: number;
  mean20: number;
  max20: number;
  peakAccel: number;
  readErrorPct: number;
  clipping: boolean;
  /** last 3 s of velocity, mm/s */
  waveform: { t: number[]; x: number[]; y: number[]; z: number[] };
  spectrum: { hz: number[]; x: number[]; y: number[]; z: number[] };
  peaks: MotorPeak[];
  /** null: the device has no model loaded (or too little signal yet) */
  cnn: Prediction | null;
  xgb: Prediction | null;
  /** only when started with the gyroscope (6-axis motion screen) */
  motion?: LiveMotion | null;
  at: string;
}

export interface LiveOptions {
  /** also read the gyroscope (super_admin, 6-axis motion screen) */
  gyro?: boolean;
}

export interface LiveHandle {
  /** Stop measuring and return the finished session (not yet stored). */
  finish(): Session;
  cancel(): void;
  /** Change rpm / supply frequency while measuring; applies from the next frame, no restart. */
  update(rpm: number | null, supplyHz: number | null): Promise<void>;
}

export type CollectLabel = 'NORMAL' | 'UNBALANCE' | 'LOOSENESS' | 'OTHERS';
export const COLLECT_LABELS: CollectLabel[] = ['NORMAL', 'UNBALANCE', 'LOOSENESS', 'OTHERS'];

export interface CollectConfig {
  /** record the machine OFF to build the noise profile (no CSV is written) */
  noise?: boolean;
  machineId: string;
  machineName?: string;
  durationSec: number;
  filename: string;
  label: CollectLabel;
}

export interface CollectFile {
  filename: string;
  /** identifies the recording inside its CSV file (a file can hold several) */
  sampleId: number;
  label: CollectLabel;
  machineName: string;
  durationSec: number;
  rows: number;
  sizeMb: number;
  at: string;
}

export interface AxisStats {
  min: number;
  max: number;
  mean: number;
  rms: number;
}

export interface CollectPreview {
  /** velocity (mm/s) of every sample */
  stats: { x: AxisStats; y: AxisStats; z: AxisStats };
  /** whole recording, reduced for drawing: t in s, x/y/z velocity in mm/s */
  time: { t: number[]; x: number[]; y: number[]; z: number[] };
  /** whole recording: x/y/z amplitude (peak mm/s) per frequency */
  spectrum: { hz: number[]; x: number[]; y: number[]; z: number[] };
}

export interface CollectOverview {
  files: CollectFile[];
  counts: Record<CollectLabel, number>;
}

export type CollectRunState = 'calibrating' | 'waiting' | 'recording' | 'saving';

export interface CollectHandle {
  /** Step 2: the motor is on, start writing. Valid after state `waiting`. */
  record(): Promise<void>;
  /** Stop and discard the running recording. */
  cancel(): void;
}

export interface NetworkOverview {
  ssid: string | null;
  signal: string;
  ip: string;
  host: string;
  remote: { connected: boolean; via: string };
  hotspot: { ssid: string; on: boolean; ip: string };
  saved: { ssid: string; active: boolean; lastUsed: string | null }[];
}

export interface Account {
  id: number;
  username: string;
  role: Profile['role'];
  createdAt: string;
  /** the signed-in person; their own role and account cannot be changed here */
  isSelf: boolean;
}

export interface AuditItem {
  id: number;
  at: string;
  timeSynced: boolean;
  /** null: operator command line, unknown or deleted user */
  username: string | null;
  action: string;
  target: string | null;
  detail: string | null;
}

export interface DeviceDetails {
  deviceId: string;
  sensorModel: string;
  sensorOk: boolean;
  timeSynced: boolean;
}

export interface HsPoint {
  /** volts at the ADS1115 input AIN0 */
  volts: number;
  /** velocity RMS in mm/s at that voltage */
  value: number;
}

/** Straight line through two known points: volts at the ADC -> velocity RMS (mm/s). Field names as the API sends them. */
export interface HsConfig {
  a: HsPoint;
  b: HsPoint;
}

/** What one finished recording of the reference sensor stored. */
export interface HsResult {
  id: number;
  mean_mms: number;
  min_mms: number;
  max_mms: number;
  samples: number;
  duration_s: number;
  volts_mean: number;
  /** some reading was outside the sensor's 0-5 V: check the wire, the pin and the supply */
  out_of_range: boolean;
}

export interface HsSetup {
  /** seconds to record and store; null = live view only (nothing is stored) */
  durationSec: number | null;
  point: string;
  machineId: string | null;
}

export interface HsState {
  state: 'idle' | 'connecting' | 'running' | 'done' | 'error';
  message: string | null;
  progress: { elapsed_s: number; duration_s: number | null; samples: number } | null;
  /** the live window: one-second averages of the last minute, mm/s; null until the first full second */
  live: { now: number; min20: number; mean20: number; max20: number; history: number[] } | null;
  /** the latest single reading, mm/s from the saved mapping */
  current: { volts: number; value: number } | null;
  result: HsResult | null;
  config: HsConfig;
  /** false until a mapping was saved: the default is only a placeholder */
  configured: boolean;
}

/** A stored recording; `main` is the machine's latest saved session of the main sensor and how far it is from this one. */
export interface HsReading {
  id: number;
  at: string;
  time_synced: boolean;
  machine_id: string | null;
  point: string;
  duration_s: number;
  samples: number;
  mean_mms: number;
  min_mms: number;
  max_mms: number;
  out_of_range: boolean;
  by: string;
  main: { at: string; rms: number; diff_pct: number | null } | null;
}

export interface HsHandle {
  cancel(): void;
}
