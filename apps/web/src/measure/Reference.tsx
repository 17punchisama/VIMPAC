import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ApiError } from '../api/client';
import { useApi } from '../hooks';
import { SignalChart, type AxisKey } from './charts';
import { useMeasure } from './context';
import { mmss } from './format';
import { ErrorNote } from './Shell';
import type { HsConfig, HsFrame, HsHandle, HsQuantity, HsState, LiveFrame, LiveHandle, MachineSetup } from './types';

const AXES: AxisKey[] = ['x', 'y', 'z'];
const ONLY_X: Record<AxisKey, boolean> = { x: true, y: false, z: false };
/** Live session of the main sensor for the comparison only: no machine, no motor lines. */
const PROBE: MachineSetup = { name: 'Calibration', id: 'calibration', kw: 1, base: 'rigid', rpm: null, supplyHz: null, customLimit: null };
const KEEP = 30; // frames in the running comparison
const BAND_HZ = 10; // the velocity band starts here; lower frequencies are not in either number

const UNIT: Record<HsQuantity, string> = { accel_g: 'g', velocity_mms: 'mm/s' };
const num = (v: number, d = 2) => (Number.isFinite(v) ? v.toFixed(d) : '—');

/** Frequency of the strongest spectrum line inside the velocity band. */
export function dominantHz(hz: number[], v: number[]): number | null {
  let best = -1;
  for (let i = 0; i < hz.length; i++) if (hz[i] >= BAND_HZ && (best < 0 || v[i] > v[best])) best = i;
  return best < 0 ? null : hz[best];
}

/** Percent by which `x` differs from the reference `ref` (positive: reads higher than the reference). */
export function diffPct(x: number, ref: number): number | null {
  return ref > 0 ? ((x - ref) / ref) * 100 : null;
}

const signed = (p: number | null) => (p === null ? '—' : `${p > 0 ? '+' : ''}${p.toFixed(1)}%`);

function MappingForm() {
  const measure = useMeasure();
  const cfg = useApi(() => measure.hsConfig(), [measure]);
  const [form, setForm] = useState<{ quantity: HsQuantity; av: string; aval: string; bv: string; bval: string; lp: string; hp: string } | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (cfg.data && !form) {
      const c = cfg.data;
      setForm({ quantity: c.quantity, av: String(c.a.volts), aval: String(c.a.value), bv: String(c.b.volts), bval: String(c.b.value), lp: c.lowpass_hz === null ? '' : String(c.lowpass_hz), hp: c.highpass_hz === null ? '' : String(c.highpass_hz) });
    }
  }, [cfg.data, form]);

  if (cfg.error) return <ErrorNote error={cfg.error} retry={cfg.reload} />;
  if (!form) return <p role="status">Loading…</p>;
  const set = (patch: Partial<typeof form>) => {
    setForm({ ...form, ...patch });
    setSaved(false);
  };
  // an empty cutoff means there is no such filter
  const cutoff = (v: string) => (v.trim() === '' ? null : Number(v));
  const parsed: HsConfig = {
    quantity: form.quantity,
    a: { volts: Number(form.av), value: Number(form.aval) },
    b: { volts: Number(form.bv), value: Number(form.bval) },
    lowpass_hz: cutoff(form.lp),
    highpass_hz: cutoff(form.hp),
  };
  const cutoffOk = [parsed.lowpass_hz, parsed.highpass_hz].every((c) => c === null || (Number.isFinite(c) && c > 0 && c <= 100000));
  const nums = [parsed.a.volts, parsed.a.value, parsed.b.volts, parsed.b.value];
  const valid = form.av !== '' && form.aval !== '' && form.bv !== '' && form.bval !== '' && nums.every(Number.isFinite) && parsed.a.volts !== parsed.b.volts && parsed.a.value !== parsed.b.value && parsed.a.volts >= 0 && parsed.b.volts >= 0 && cutoffOk;
  const unit = UNIT[form.quantity];

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await measure.saveHsConfig(parsed);
      setSaved(true);
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError('network', 0, String(err)));
    }
  };

  return (
    <form className="vz-form" aria-label="Sensor mapping" onSubmit={(e) => void submit(e)}>
      <p>
        Tell the system how volts at the Arduino pin become a value: give two points the sensor is known to produce (from its datasheet). Example for 100 mV/g about 3 V: 3.0 V = 0 g and 3.1 V = 1 g. See
        docs/hs-reference-setup.md.
      </p>
      <div className="vz-fieldset vz-fieldset--row">
        <label>
          Sensor output
          <select value={form.quantity} onChange={(e) => set({ quantity: e.target.value as HsQuantity })}>
            <option value="accel_g">Acceleration (g)</option>
            <option value="velocity_mms">Velocity (mm/s)</option>
          </select>
        </label>
      </div>
      <div className="vz-fieldset vz-fieldset--row">
        <label>
          Point A · volts at the ADC pin (V)
          <input inputMode="decimal" value={form.av} onChange={(e) => set({ av: e.target.value })} />
        </label>
        <label>
          Point A · value ({unit})
          <input inputMode="decimal" value={form.aval} onChange={(e) => set({ aval: e.target.value })} />
        </label>
        <label>
          Point B · volts at the ADC pin (V)
          <input inputMode="decimal" value={form.bv} onChange={(e) => set({ bv: e.target.value })} />
        </label>
        <label>
          Point B · value ({unit})
          <input inputMode="decimal" value={form.bval} onChange={(e) => set({ bval: e.target.value })} />
        </label>
      </div>
      <div className="vz-fieldset vz-fieldset--row">
        <label>
          Low-pass in front of the pin · cutoff (Hz)
          <input inputMode="decimal" value={form.lp} onChange={(e) => set({ lp: e.target.value })} placeholder="none" />
          <small>1 / (2π · R · C). 1 kΩ with 0.22 µF is 723 Hz. Leave empty if there is none.</small>
        </label>
        <label>
          AC-coupling high-pass · cutoff (Hz)
          <input inputMode="decimal" value={form.hp} onChange={(e) => set({ hp: e.target.value })} placeholder="none" />
          <small>1 µF with 100 kΩ is 1.6 Hz. Leave empty when the sensor is wired straight to the pin.</small>
        </label>
      </div>
      <p className="vz-hint">
        These filters and the Arduino&apos;s averaging lower the reading as the frequency rises (about −2.5% at 100 Hz and −15% at 250 Hz with the values above). The device divides that known effect out between 10 and 250 Hz, so
        the cutoffs must match the parts you fitted: measure R and C with a meter.
      </p>
      <div className="vz-row">
        <button type="submit" className="vz-btn" disabled={!valid}>
          Save mapping
        </button>
        {saved && (
          <span className="vz-hint" role="status">
            Saved. It applies the next time you start reading.
          </span>
        )}
        {!valid && <span className="vz-hint">Both points need numbers that differ in volts and in value; a cutoff must be above 0 or empty.</span>}
      </div>
      {error && <ErrorNote error={error} />}
    </form>
  );
}

function Stat({ title, value, unit, note }: { title: string; value: string; unit: string; note?: string }) {
  return (
    <div className="vz-card vz-stat">
      <span>{title}</span>
      <strong>
        {value} <small>{unit}</small>
      </strong>
      {note && <small>{note}</small>}
    </div>
  );
}

interface Pair {
  hs: number;
  mpu: number;
}

function Compare({ hs, mpu, axis, setAxis, pairs }: { hs: HsFrame; mpu: LiveFrame | null; axis: AxisKey; setAxis: (a: AxisKey) => void; pairs: Pair[] }) {
  const mHz = mpu ? dominantHz(mpu.spectrum.hz, mpu.spectrum[axis]) : null;
  const hHz = dominantHz(hs.spectrum.hz, hs.spectrum.v);
  const sumHs = pairs.reduce((a, p) => a + p.hs, 0);
  const sumMpu = pairs.reduce((a, p) => a + p.mpu, 0);
  const avg = pairs.length >= 5 ? diffPct(sumMpu, sumHs) : null;
  return (
    <section className="vz-card" aria-label="Comparison">
      <div className="vz-card__head">
        <div>
          <h2>GY-521 against the reference</h2>
          <p>Both read the same machine in the 10–250 Hz band. The reference sensor is taken as the true value.</p>
        </div>
        <label className="vz-field">
          GY-521 axis to compare
          <select value={axis} onChange={(e) => setAxis(e.target.value as AxisKey)}>
            {AXES.map((k) => (
              <option key={k} value={k}>
                {k.toUpperCase()}
              </option>
            ))}
          </select>
        </label>
      </div>
      {!mpu ? (
        <p role="status">Levelling the GY-521 against gravity. Hold it still…</p>
      ) : (
        <table className="vz-table vz-table--compact">
          <thead>
            <tr>
              <th scope="col">Value</th>
              <th scope="col">Reference</th>
              <th scope="col">GY-521 ({axis.toUpperCase()})</th>
              <th scope="col">GY-521 vs reference</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">Velocity RMS (mm/s)</th>
              <td>{num(hs.rms)}</td>
              <td>{num(mpu.rms[axis])}</td>
              <td>
                <b>{signed(diffPct(mpu.rms[axis], hs.rms))}</b>
              </td>
            </tr>
            <tr>
              <th scope="row">Displacement p-p (µm)</th>
              <td>{num(hs.displacement, 1)}</td>
              <td>{num(mpu.displacement[axis], 1)}</td>
              <td>
                <b>{signed(diffPct(mpu.displacement[axis], hs.displacement))}</b>
              </td>
            </tr>
            <tr>
              <th scope="row">Strongest frequency (Hz)</th>
              <td>{hHz === null ? '—' : num(hHz, 1)}</td>
              <td>{mHz === null ? '—' : num(mHz, 1)}</td>
              <td>
                <b>{hHz !== null && mHz !== null ? `${mHz - hHz > 0 ? '+' : ''}${(mHz - hHz).toFixed(1)} Hz` : '—'}</b>
              </td>
            </tr>
            <tr>
              <th scope="row">
                Velocity RMS, average of the last {pairs.length} seconds
              </th>
              <td>{pairs.length ? num(sumHs / pairs.length) : '—'}</td>
              <td>{pairs.length ? num(sumMpu / pairs.length) : '—'}</td>
              <td>
                <b>{signed(avg)}</b>
              </td>
            </tr>
          </tbody>
        </table>
      )}
      <p className="vz-hint">
        Compare while the machine runs steadily, and read the averaged row. A single second moves with the machine itself. Choose the GY-521 axis that points the same way as the reference sensor.
      </p>
    </section>
  );
}

export function Reference() {
  const measure = useMeasure();
  const [running, setRunning] = useState(false);
  const [compare, setCompare] = useState(true);
  const [axis, setAxis] = useState<AxisKey>('z');
  const [hs, setHs] = useState<HsState | null>(null);
  const [mpu, setMpu] = useState<LiveFrame | null>(null);
  const [pairs, setPairs] = useState<Pair[]>([]);
  const [error, setError] = useState<ApiError | null>(null);
  const hsHandle = useRef<HsHandle | null>(null);
  const mpuHandle = useRef<LiveHandle | null>(null);
  const lastMpu = useRef<LiveFrame | null>(null);
  const lastAt = useRef('');
  const axisRef = useRef(axis);
  axisRef.current = axis;

  useEffect(() => {
    if (!running) return;
    setHs(null);
    setMpu(null);
    setPairs([]);
    setError(null);
    lastMpu.current = null;
    lastAt.current = '';
    const fail = (e: ApiError) => {
      setError(e);
      setRunning(false);
    };
    hsHandle.current = measure.startHs({ rpm: null, supplyHz: null }, (st) => {
      setHs(st);
      const f = st.frame;
      if (f && f.at !== lastAt.current) {
        lastAt.current = f.at;
        const m = lastMpu.current;
        if (m) setPairs((p) => [...p, { hs: f.rms, mpu: m.rms[axisRef.current] }].slice(-KEEP));
      }
    }, fail);
    if (compare) {
      try {
        mpuHandle.current = measure.startLive(PROBE, (f) => {
          lastMpu.current = f;
          setMpu(f);
        }, fail);
      } catch (e) {
        fail(e instanceof ApiError ? e : new ApiError('network', 0, String(e)));
      }
    }
    return () => {
      hsHandle.current?.cancel();
      mpuHandle.current?.cancel();
      hsHandle.current = mpuHandle.current = null;
    };
    // `compare` is only read when starting: changing it while running must not restart the session
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [measure, running]);

  const frame = hs?.frame ?? null;

  return (
    <section className="vz-card" aria-labelledby="vz-ref-h">
      <div className="vz-card__head">
        <div>
          <h2 id="vz-ref-h">Reference sensor (Hansford HS-421T)</h2>
          <p>Live signal from the industrial sensor, read through an Arduino on USB. Use it to check whether the GY-521 reads the same vibration.</p>
        </div>
        <div className="vz-row">
          {frame && running && (
            <span className="vz-live">
              <i className="vz-dot vz-dot--live" aria-hidden="true" /> Reading live · {mmss(frame.elapsedSec)}
            </span>
          )}
          <button type="button" className={`vz-btn ${running ? '' : 'vz-btn--primary'}`} onClick={() => setRunning((r) => !r)}>
            {running ? 'Stop' : 'Start reading'}
          </button>
        </div>
      </div>
      {measure.mode === 'mock' && (
        <p className="vz-note vz-note--info" role="note">
          Demo mode: the reference signal is simulated. Nothing is read from an Arduino.
        </p>
      )}
      <details open>
        <summary>Sensor mapping</summary>
        <MappingForm />
      </details>
      <label className="vz-check">
        <input type="checkbox" checked={compare} onChange={(e) => setCompare(e.target.checked)} disabled={running} /> Also read the GY-521 and compare (starting stops any other live measurement)
      </label>
      {error && <ErrorNote error={error} />}
      {hs && !hs.configured && (
        <p className="vz-note vz-note--bad" role="alert">
          No sensor mapping has been saved. The values below use a placeholder and are not real. Save the mapping first.
        </p>
      )}
      {running && !frame && !error && <p role="status">Connecting to the Arduino and collecting the first seconds… (about 5 s)</p>}

      {frame && (
        <>
          <div className="vz-grid vz-grid--stats">
            <Stat title="Velocity RMS" value={num(frame.rms)} unit="mm/s" note={`last 20 s: ${num(frame.min20)}–${num(frame.max20)}`} />
            <Stat title="Displacement p-p" value={num(frame.displacement, 1)} unit="µm" />
            <Stat title="Peak acceleration" value={num(frame.peakAccel)} unit="m/s²" />
            <Stat title="Samples lost" value={num(frame.dropPct, 1)} unit="%" note={`${frame.sampleRateHz.toFixed(0)} Hz · ${frame.adcBits}-bit sums`} />
          </div>
          <p className="vz-hint">
            Corrected for {frame.correction.oversample > 1 ? `${frame.correction.oversample}× averaging in the Arduino` : 'no averaging'}
            {frame.correction.lowpassHz !== null ? `, low-pass ${num(frame.correction.lowpassHz, 0)} Hz` : ''}
            {frame.correction.highpassHz !== null ? `, high-pass ${num(frame.correction.highpassHz, 1)} Hz` : ''} (10–250 Hz). Above 250 Hz nothing is corrected.
          </p>
          {(frame.clipping || frame.dropPct > 1) && (
            <p className="vz-note vz-note--bad" role="alert">
              {frame.clipping ? 'The signal reaches the ends of the Arduino input range, so the values are cut off. Lower the gain or check the bias. ' : ''}
              {frame.dropPct > 1 ? 'More than 1% of the samples were lost on the USB link. Check the cable.' : ''}
            </p>
          )}
          <div className="vz-split">
            <div className="vz-card">
              <h3>Velocity, last 3 seconds (mm/s)</h3>
              <SignalChart label="Reference velocity over the last 3 seconds" xs={frame.waveform.t} series={{ x: frame.waveform.v, y: [], z: [] }} shown={ONLY_X} unit="s" signed />
            </div>
            <div className="vz-card">
              <h3>Spectrum (peak mm/s)</h3>
              <SignalChart label="Reference velocity spectrum" xs={frame.spectrum.hz} series={{ x: frame.spectrum.v, y: [], z: [] }} shown={ONLY_X} unit="Hz" tickStep={50} />
            </div>
          </div>
          {compare && <Compare hs={frame} mpu={mpu} axis={axis} setAxis={setAxis} pairs={pairs} />}
        </>
      )}
    </section>
  );
}
