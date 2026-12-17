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

export type HsQuantity = 'accel_g' | 'velocity_mms';

export interface HsPoint {
  /** volts at the Arduino ADC pin */
  volts: number;
  /** physical value at that voltage (g or mm/s, see HsQuantity) */
  value: number;
}

/** Straight line through two known points: volts at the ADC -> acceleration or velocity. */
export interface HsConfig {
  quantity: HsQuantity;
  a: HsPoint;
  b: HsPoint;
  /** -3 dB cutoff of the low-pass in front of the Arduino pin, Hz; null = none (field names as the API sends them) */
  lowpass_hz: number | null;
  /** -3 dB cutoff of the AC-coupling high-pass, Hz; null = DC-coupled */
  highpass_hz: number | null;
}

/** One second of the reference sensor (one channel). Velocity in mm/s, displacement peak-to-peak in µm. */
export interface HsFrame {
  elapsedSec: number;
  rms: number;
  displacement: number;
  level: number;
  min20: number;
  mean20: number;
  max20: number;
  /** m/s² */
  peakAccel: number;
  /** percent of samples lost since the last frame */
  dropPct: number;
  clipping: boolean;
  sampleRateHz: number;
  adcBits: number;
  /** what was divided out of this frame: averaging in the Arduino and the filters in front of its pin */
  correction: { oversample: number; lowpassHz: number | null; highpassHz: number | null };
  waveform: { t: number[]; v: number[] };
  spectrum: { hz: number[]; v: number[] };
  peaks: { label: string; hz: number; v: number }[];
  at: string;
}

export interface HsState {
  state: 'idle' | 'connecting' | 'running' | 'error';
  message: string | null;
  frame: HsFrame | null;
  config: HsConfig;
  /** false until a mapping was saved: the default is only a placeholder */
  configured: boolean;
}

export interface HsHandle {
  cancel(): void;
}
