import type { Axis, AxisArrays, LiveFrame, MachineState } from '../types';

/** Small deterministic PRNG so mock data and tests are reproducible. */
export function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const AXES: Axis[] = ['x', 'y', 'z'];
export const WINDOW_SAMPLES = 256;

interface Tone {
  hz: number;
  amp: number;
}

function tonesFor(state: MachineState, axis: Axis): Tone[] {
  const k = axis === 'x' ? 1 : axis === 'y' ? 0.7 : 0.45;
  const base: Tone[] = [
    { hz: 25, amp: 0.5 * k },
    { hz: 50, amp: 0.25 * k },
  ];
  if (state === 'watch') base.push({ hz: 95, amp: 0.25 * k });
  if (state === 'anomaly') base.push({ hz: 95, amp: 0.7 * k }, { hz: 140, amp: 0.5 * k });
  return base;
}

/** Synthetic waveform + spectrum. Spectrum frequency axis is 0..sampleRate/2 (WINDOW_SAMPLES/2 bins). */
export function synthSignal(
  state: MachineState,
  sampleRate: number,
  seq: number,
  seed = 1,
): { waveform: AxisArrays; spectrum: AxisArrays } {
  const rnd = mulberry32(seed * 7919 + seq);
  const waveform = { x: [], y: [], z: [] } as AxisArrays;
  const spectrum = { x: [], y: [], z: [] } as AxisArrays;
  const bins = WINDOW_SAMPLES / 2;
  const nyquist = sampleRate / 2;
  for (const axis of AXES) {
    const tones = tonesFor(state, axis);
    const phase = seq * 0.37;
    for (let n = 0; n < WINDOW_SAMPLES; n++) {
      const t = n / sampleRate;
      let v = (rnd() - 0.5) * 0.12;
      for (const tone of tones) v += tone.amp * Math.sin(2 * Math.PI * tone.hz * t + phase);
      waveform[axis].push(Number(v.toFixed(4)));
    }
    for (let b = 0; b < bins; b++) {
      const f = (b / bins) * nyquist;
      let m = 0.01 + rnd() * 0.015;
      for (const tone of tones) m += tone.amp * Math.exp(-(((f - tone.hz) / 3) ** 2));
      spectrum[axis].push(Number(m.toFixed(4)));
    }
  }
  return { waveform, spectrum };
}

export function synthFrame(
  machineId: number,
  state: MachineState,
  sampleRate: number,
  seq: number,
  timeSynced: boolean,
): LiveFrame {
  return {
    machine_id: machineId,
    seq,
    sample_rate_hz: sampleRate,
    time_synced: timeSynced,
    ...synthSignal(state, sampleRate, seq),
  };
}
