import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ApiError } from '../api/client';
import { useApi } from '../hooks';
import { SignalChart, type AxisKey } from './charts';
import { useMeasure } from './context';
import { download, mmss } from './format';
import { ErrorNote } from './Shell';
import type { HsConfig, HsFrame, HsHandle, HsQuantity, HsState } from './types';

const ONLY_X: Record<AxisKey, boolean> = { x: true, y: false, z: false };
const BAND_HZ = 10; // the velocity band starts here; lower frequencies are not in the numbers

const UNIT: Record<HsQuantity, string> = { accel_g: 'g', velocity_mms: 'mm/s' };
const num = (v: number, d = 2) => (Number.isFinite(v) ? v.toFixed(d) : '—');

/** Frequency of the strongest spectrum line inside the velocity band. */
export function dominantHz(hz: number[], v: number[]): number | null {
  let best = -1;
  for (let i = 0; i < hz.length; i++) if (hz[i] >= BAND_HZ && (best < 0 || v[i] > v[best])) best = i;
  return best < 0 ? null : hz[best];
}

export interface ReferenceInfo {
  point: string;
  rpm: number | null;
  supplyHz: number | null;
}

/** A reading as CSV, so it can be put next to a later measurement of the main sensor. Same quantities and units. */
export function referenceCsv(f: HsFrame, info: ReferenceInfo): string {
  // quoted, and never starting like a spreadsheet formula
  const text = (v: string) => `"${v.replace(/^[=+\-@\t\r]+/, '').replace(/"/g, '""')}"`;
  const rows: (string | number)[][] = [
    ['sensor', 'HS-421T reference'],
    ['measurement point', text(info.point)],
    ['time', f.at],
    ['speed (rpm)', info.rpm ?? ''],
    ['supply (Hz)', info.supplyHz ?? ''],
    ['velocity RMS (mm/s)', f.rms],
    ['displacement p-p (um)', f.displacement],
    ['min 20 s (mm/s)', f.min20],
    ['mean 20 s (mm/s)', f.mean20],
    ['max 20 s (mm/s)', f.max20],
    ['peak acceleration (m/s^2)', f.peakAccel],
    ['strongest frequency (Hz)', dominantHz(f.spectrum.hz, f.spectrum.v) ?? ''],
    ['sample rate (Hz)', f.sampleRateHz],
    ['samples lost (%)', f.dropPct],
    ['clipping', f.clipping ? 'yes' : 'no'],
    [],
    ['motor line', 'Hz', 'peak (mm/s)'],
    ...f.peaks.map((p) => [text(p.label), p.hz, p.v]),
    [],
    ['frequency (Hz)', 'velocity peak (mm/s)'],
    ...f.spectrum.hz.map((hz, i) => [hz, f.spectrum.v[i]]),
  ];
  return rows.map((r) => r.join(',')).join('\n');
}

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
        Tell the system how the voltage at the ADS1115 becomes a value: give two points the sensor is known to produce (from its datasheet). Example for 100 mV/g about a 3 V bias: 3.0 V = 0 g and 3.1 V = 1 g. See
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
          Point A · volts at the ADC input (V)
          <input inputMode="decimal" value={form.av} onChange={(e) => set({ av: e.target.value })} />
        </label>
        <label>
          Point A · value ({unit})
          <input inputMode="decimal" value={form.aval} onChange={(e) => set({ aval: e.target.value })} />
        </label>
        <label>
          Point B · volts at the ADC input (V)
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
          <small>1 / (2π · R · C). 10 kΩ with 47 nF is 339 Hz. Leave empty if there is none.</small>
        </label>
        <label>
          AC-coupling high-pass · cutoff (Hz)
          <input inputMode="decimal" value={form.hp} onChange={(e) => set({ hp: e.target.value })} placeholder="none" />
          <small>1 µF with 100 kΩ is 1.6 Hz. Leave empty when the sensor is wired straight to the pin.</small>
        </label>
      </div>
      <p className="vz-hint">
        These filters and the ADS1115&apos;s averaging lower the reading as the frequency rises (about −6% at 100 Hz and −30% at 250 Hz with the values above). The device divides that known effect out between 10 and 250 Hz, so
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

export function Reference() {
  const measure = useMeasure();
  const [running, setRunning] = useState(false);
  const [hs, setHs] = useState<HsState | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [point, setPoint] = useState('');
  const [rpm, setRpm] = useState('');
  const [supply, setSupply] = useState('');
  const hsHandle = useRef<HsHandle | null>(null);
  const positive = (v: string) => (Number(v) > 0 ? Number(v) : null);
  const info: ReferenceInfo = { point, rpm: positive(rpm), supplyHz: positive(supply) };

  useEffect(() => {
    if (!running) return;
    setHs(null);
    setError(null);
    hsHandle.current = measure.startHs({ rpm: positive(rpm), supplyHz: positive(supply) }, setHs, (e) => {
      setError(e);
      setRunning(false);
    });
    return () => {
      hsHandle.current?.cancel();
      hsHandle.current = null;
    };
    // rpm and supply are read when starting; their fields are disabled while running
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [measure, running]);

  const frame = hs?.frame ?? null;

  return (
    <section className="vz-card" aria-labelledby="vz-ref-h">
      <div className="vz-card__head">
        <div>
          <h2 id="vz-ref-h">Reference sensor (Hansford HS-421T)</h2>
          <p>Live signal from the industrial sensor, read through an ADS1115 ADC. It shows the same quantities as a normal measurement, so a saved result can be compared with the GY-521 later.</p>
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
          Demo mode: the reference signal is simulated. Nothing is read from the ADS1115.
        </p>
      )}
      <details open>
        <summary>Sensor mapping</summary>
        <MappingForm />
      </details>
      <div className="vz-fieldset vz-fieldset--row">
        <label>
          Measurement point
          <input value={point} onChange={(e) => setPoint(e.target.value)} placeholder="e.g. motor 1, drive-end bearing" />
        </label>
        <label>
          Speed (rpm)
          <input inputMode="decimal" value={rpm} onChange={(e) => setRpm(e.target.value)} disabled={running} placeholder="none" />
        </label>
        <label>
          Supply (Hz)
          <input inputMode="decimal" value={supply} onChange={(e) => setSupply(e.target.value)} disabled={running} placeholder="none" />
        </label>
      </div>
      {error && <ErrorNote error={error} />}
      {hs && !hs.configured && (
        <p className="vz-note vz-note--bad" role="alert">
          No sensor mapping has been saved. The values below use a placeholder and are not real. Save the mapping first.
        </p>
      )}
      {running && !frame && !error && <p role="status">Starting the ADS1115 and collecting the first seconds… (about 5 s)</p>}

      {frame && (
        <>
          <div className="vz-grid vz-grid--stats">
            <Stat title="Velocity RMS" value={num(frame.rms)} unit="mm/s" />
            <Stat title="Displacement p-p" value={num(frame.displacement, 1)} unit="µm" />
            <Stat title="Min, 20 s" value={num(frame.min20)} unit="mm/s" />
            <Stat title="Mean, 20 s" value={num(frame.mean20)} unit="mm/s" />
            <Stat title="Max, 20 s" value={num(frame.max20)} unit="mm/s" />
            <Stat title="Peak acceleration" value={num(frame.peakAccel)} unit="m/s²" />
            <Stat title="Samples lost" value={num(frame.dropPct, 1)} unit="%" note={`${frame.sampleRateHz.toFixed(0)} Hz · ${frame.adcBits}-bit`} />
          </div>
          <p className="vz-hint">
            Corrected for the ADS1115&apos;s averaging
            {frame.correction.lowpassHz !== null ? `, low-pass ${num(frame.correction.lowpassHz, 0)} Hz` : ''}
            {frame.correction.highpassHz !== null ? `, high-pass ${num(frame.correction.highpassHz, 1)} Hz` : ''} (10–250 Hz). Above 250 Hz nothing is corrected.
          </p>
          {(frame.clipping || frame.dropPct > 1) && (
            <p className="vz-note vz-note--bad" role="alert">
              {frame.clipping ? 'The signal reaches the ends of the ADS1115 input range, so the values are cut off. The reading stops at the 3.3 V supply: check the sensor bias. ' : ''}
              {frame.dropPct > 1 ? 'More than 1% of the samples were lost between the ADS1115 and the Pi. Check the wiring and the I2C bus speed.' : ''}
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
          {frame.peaks.length > 0 && (
            <table className="vz-table vz-table--compact" aria-label="Vibration at motor frequencies">
              <thead>
                <tr>
                  <th scope="col">Frequency</th>
                  <th scope="col">Hz</th>
                  <th scope="col">mm/s</th>
                </tr>
              </thead>
              <tbody>
                {frame.peaks.map((p) => (
                  <tr key={p.label}>
                    <th scope="row">{p.label}</th>
                    <td>{p.hz.toFixed(1)}</td>
                    <td>{p.v.toFixed(2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <div className="vz-row">
            <button type="button" className="vz-btn" disabled={!hs?.configured} onClick={() => download(`reference-${Date.now()}.csv`, referenceCsv(frame, info))}>
              Save result (CSV)
            </button>
            <span className="vz-hint">{hs?.configured ? 'Saves the values shown now. You can press it while reading or after Stop.' : 'Save the sensor mapping first.'}</span>
          </div>
        </>
      )}
    </section>
  );
}
