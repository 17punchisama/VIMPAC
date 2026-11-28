import type { components } from './schema';

type Raw = components['schemas'];
/** The generated types mark every property optional (no `required` in the contract); the API always fills them. */
type Req<T> = { [K in keyof T]-?: T[K] };
type S = { [K in keyof Raw]: Req<Raw[K]> };

export type Machine = Omit<S['Machine'], 'state'> & { state: MachineState };
export type MachineState = 'normal' | 'watch' | 'anomaly' | 'no_data';
export type MachineSummary = S['MachineSummary'];
export type User = S['User'];
export type DeviceInfo = S['DeviceInfo'];
export type DeviceStatus = S['DeviceStatus'];
export type SensorConfig = S['SensorConfig'];
export type AnomalyScore = S['AnomalyScore'];
export type Event = S['Event'];
export type BaselineStatus = S['BaselineStatus'];
export type DetectorSettings = S['DetectorSettings'];
export type ModelInfo = S['ModelInfo'];
export type NetworkStatus = S['NetworkStatus'];

export type Axis = 'x' | 'y' | 'z';
export type AxisArrays = Record<Axis, number[]>;

/**
 * The contract leaves waveform/spectrum shapes as `object` (TBD with sensor-signal).
 * Assumption used by the mock and the UI: x/y/z arrays; spectrum frequency axis is
 * 0..sample_rate_hz/2 evenly spaced. Requested to be pinned in docs/requests.md.
 */
export interface LiveFrame {
  machine_id: number;
  seq: number;
  sample_rate_hz: number;
  time_synced: boolean;
  waveform: AxisArrays;
  spectrum: AxisArrays;
}

export interface LatestSignal {
  sample_rate_hz: number;
  axes: { waveform: AxisArrays; spectrum: AxisArrays };
}

export interface MachineOverview {
  machine: Machine;
  score: AnomalyScore | null;
  stats: { rms: number; dominant_frequency: number; crest_factor: number; kurtosis: number } | null;
  latest_signal: LatestSignal | null;
  latest_events: Event[];
  device: DeviceInfo;
}

export interface EventFilters {
  false_alarm?: boolean;
  has_raw?: boolean;
  limit?: number;
}

export interface RawDownload {
  csv: string;
  filename: string;
  timeSynced: boolean;
}
