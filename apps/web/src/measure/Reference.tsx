import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ApiError } from '../api/client';
import { useApi } from '../hooks';
import { SignalChart, type AxisKey } from './charts';
import { useMeasure } from './context';
import { clock, mmss, shortDate } from './format';
import { ErrorNote } from './Shell';
import type { HsConfig, HsHandle, HsReading, HsState } from './types';

const ONLY_X: Record<AxisKey, boolean> = { x: true, y: false, z: false };
const num = (v: number, d = 2) => (Number.isFinite(v) ? v.toFixed(d) : '—');
const DURATIONS = [30, 60, 120, 300];

/** "+10.0 %" / "−4.2 %": how far the main sensor is from the reference. */
export function diffText(pct: number | null): string {
  if (pct === null || !Number.isFinite(pct)) return '—';
  return `${pct > 0 ? '+' : pct < 0 ? '−' : ''}${Math.abs(pct).toFixed(1)} %`;
}

function MappingForm() {
  const measure = useMeasure();
  const cfg = useApi(() => measure.hsConfig(), [measure]);
  const [form, setForm] = useState<{ av: string; aval: string; bv: string; bval: string } | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (cfg.data && !form) {
      const c = cfg.data;
      setForm({ av: String(c.a.volts), aval: String(c.a.value), bv: String(c.b.volts), bval: String(c.b.value) });
    }
  }, [cfg.data, form]);

  if (cfg.error) return <ErrorNote error={cfg.error} retry={cfg.reload} />;
  if (!form) return <p role="status">Loading…</p>;
  const set = (patch: Partial<typeof form>) => {
    setForm({ ...form, ...patch });
    setSaved(false);
  };
  const parsed: HsConfig = { a: { volts: Number(form.av), value: Number(form.aval) }, b: { volts: Number(form.bv), value: Number(form.bval) } };
  const nums = [parsed.a.volts, parsed.a.value, parsed.b.volts, parsed.b.value];
  const valid =
    [form.av, form.aval, form.bv, form.bval].every((v) => v.trim() !== '') &&
    nums.every(Number.isFinite) &&
    parsed.a.volts !== parsed.b.volts &&
    parsed.a.value !== parsed.b.value &&
    parsed.a.volts >= 0 &&
    parsed.b.volts >= 0 &&
    parsed.a.volts <= 10 &&
    parsed.b.volts <= 10;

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
        The 0–5 V output is the velocity RMS the sensor has already worked out. Give two points from its label: the voltage at the ADS1115 and the mm/s it stands for. For a 0–20 mm/s sensor with a 1–5 V output: 1 V = 0 mm/s and 5 V = 20 mm/s.
        See docs/hs-reference-setup.md.
      </p>
      <div className="vz-fieldset vz-fieldset--row">
        <label>
          Point A · volts at the ADC input (V)
          <input inputMode="decimal" value={form.av} onChange={(e) => set({ av: e.target.value })} />
        </label>
        <label>
          Point A · velocity RMS (mm/s)
          <input inputMode="decimal" value={form.aval} onChange={(e) => set({ aval: e.target.value })} />
        </label>
        <label>
          Point B · volts at the ADC input (V)
          <input inputMode="decimal" value={form.bv} onChange={(e) => set({ bv: e.target.value })} />
        </label>
        <label>
          Point B · velocity RMS (mm/s)
          <input inputMode="decimal" value={form.bval} onChange={(e) => set({ bval: e.target.value })} />
        </label>
      </div>
      <div className="vz-row">
        <button type="submit" className="vz-btn" disabled={!valid}>
          Save mapping
        </button>
        {saved && (
          <span className="vz-hint" role="status">
            Saved. It applies the next time you start recording.
          </span>
        )}
        {!valid && <span className="vz-hint">Both points need numbers between 0 and 10 V that differ in volts and in mm/s.</span>}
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

function Readings({ reload, readings }: { reload: () => void; readings: HsReading[] }) {
  const measure = useMeasure();
  const [error, setError] = useState<ApiError | null>(null);
  const remove = async (id: number) => {
    setError(null);
    try {
      await measure.deleteHsReading(id);
      reload();
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError('network', 0, String(err)));
    }
  };
  return (
    <section aria-label="Stored reference readings">
      <h3>Stored readings</h3>
      <p className="vz-hint">
        Each reading was recorded on its own. The GY-521 column is that machine&apos;s latest saved measurement from the Measure page (record it separately, at the same point and load); the difference is (GY-521 − HS) ÷ HS.
      </p>
      {error && <ErrorNote error={error} />}
      {readings.length === 0 ? (
        <p className="vz-hint">Nothing stored yet.</p>
      ) : (
        <div className="vz-scroll">
          <table className="vz-table vz-table--compact">
            <thead>
              <tr>
                <th scope="col">When</th>
                <th scope="col">Machine · point</th>
                <th scope="col">HS mean (mm/s)</th>
                <th scope="col">Min – max</th>
                <th scope="col">GY-521 (mm/s)</th>
                <th scope="col">Difference</th>
                <th scope="col">
                  <span className="vz-sr">Delete</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {readings.map((r) => (
                <tr key={r.id}>
                  <th scope="row">
                    {shortDate(r.at)} {clock(r.at)}
                    {!r.time_synced && <small> · time not synced</small>}
                  </th>
                  <td>
                    {r.machine_id ?? '—'}
                    {r.point ? ` · ${r.point}` : ''}
                  </td>
                  <td>
                    {num(r.mean_mms)}
                    {r.out_of_range && <small> · out of range</small>}
                  </td>
                  <td>
                    {num(r.min_mms)} – {num(r.max_mms)}
                  </td>
                  <td>{r.main ? `${num(r.main.rms)} (${shortDate(r.main.at)} ${clock(r.main.at)})` : r.machine_id ? 'not measured yet' : '—'}</td>
                  <td>{diffText(r.main?.diff_pct ?? null)}</td>
                  <td>
                    <button type="button" className="vz-btn" aria-label={`Delete reading ${r.id}`} onClick={() => void remove(r.id)}>
                      Delete
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

export function Reference() {
  const measure = useMeasure();
  const machines = useApi(() => measure.history(), [measure]);
  const readings = useApi(() => measure.hsReadings(), [measure]);
  /** what is running: a live view (nothing stored) or a timed recording (stored when done) */
  const [mode, setMode] = useState<'live' | 'record' | null>(null);
  const running = mode !== null;
  const [hs, setHs] = useState<HsState | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [point, setPoint] = useState('');
  const [machineId, setMachineId] = useState('');
  const [duration, setDuration] = useState(60);
  const handle = useRef<HsHandle | null>(null);
  const reloadReadings = readings.reload;

  useEffect(() => {
    if (!running) return;
    setHs(null);
    setError(null);
    handle.current = measure.startHs(
      { durationSec: mode === 'live' ? null : duration, point: point.trim(), machineId: machineId || null },
      (s) => {
        setHs(s);
        if (s.state === 'done') {
          setMode(null);
          reloadReadings();
        }
      },
      (e) => {
        setError(e);
        setMode(null);
      },
    );
    return () => {
      handle.current?.cancel();
      handle.current = null;
    };
    // the fields are read when starting; they are disabled while recording
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [measure, mode]);

  const progress = hs?.progress ?? null;
  const result = hs?.state === 'done' ? hs.result : null;
  const live = hs?.live ?? null;

  return (
    <section className="vz-card" aria-labelledby="vz-ref-h">
      <div className="vz-card__head">
        <div>
          <h2 id="vz-ref-h">Reference sensor (Hansford HS-421T)</h2>
          <p>
            Reads the sensor&apos;s 0–5 V velocity RMS through an ADS1115 on the same I2C bus. Live view shows the value as it changes and stores nothing; Start recording reads for a set time and stores the result. They are never compared live: record the reference, then the GY-521 on the Measure page, and compare the stored values below.
          </p>
        </div>
        <div className="vz-row">
          {running && progress && (
            <span className="vz-live">
              <i className="vz-dot vz-dot--live" aria-hidden="true" /> {mode === 'live' ? 'Live' : 'Recording'} · {mmss(progress.elapsed_s)}
              {progress.duration_s !== null ? ` / ${mmss(progress.duration_s)}` : ''}
            </span>
          )}
          {running ? (
            <button type="button" className="vz-btn" onClick={() => setMode(null)}>
              {mode === 'live' ? 'Stop' : 'Cancel'}
            </button>
          ) : (
            <>
              <button type="button" className="vz-btn" onClick={() => setMode('live')}>
                Live view
              </button>
              <button type="button" className="vz-btn vz-btn--primary" onClick={() => setMode('record')}>
                Start recording
              </button>
            </>
          )}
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
          Machine
          <select value={machineId} onChange={(e) => setMachineId(e.target.value)} disabled={running}>
            <option value="">None (not paired)</option>
            {(machines.data ?? []).map((h) => (
              <option key={h.machine.id} value={h.machine.id}>
                {h.machine.name} ({h.machine.id})
              </option>
            ))}
          </select>
        </label>
        <label>
          Measurement point
          <input value={point} onChange={(e) => setPoint(e.target.value)} disabled={running} maxLength={80} placeholder="e.g. drive-end bearing" />
        </label>
        <label>
          Recording time
          <select value={duration} onChange={(e) => setDuration(Number(e.target.value))} disabled={running}>
            {DURATIONS.map((d) => (
              <option key={d} value={d}>
                {d} seconds
              </option>
            ))}
          </select>
        </label>
      </div>
      {error && <ErrorNote error={error} />}
      {hs && !hs.configured && (
        <p className="vz-note vz-note--bad" role="alert">
          No sensor mapping has been saved. The values use a placeholder (1 V = 0 mm/s, 5 V = 20 mm/s) and may not be real. Save the mapping first.
        </p>
      )}
      {running && !progress && !error && <p role="status">Starting the ADS1115…</p>}
      {running && live && (
        <section aria-label="Live reference reading">
          <div className="vz-grid vz-grid--stats">
            <Stat title="Velocity RMS now" value={num(live.now)} unit="mm/s" note={hs?.current ? `${num(hs.current.volts, 3)} V at the ADC` : undefined} />
            <Stat title="Min, 20 s" value={num(live.min20)} unit="mm/s" />
            <Stat title="Mean, 20 s" value={num(live.mean20)} unit="mm/s" />
            <Stat title="Max, 20 s" value={num(live.max20)} unit="mm/s" />
          </div>
          <div className="vz-card">
            <h3>Last minute (mm/s, one point per second)</h3>
            <SignalChart label="Reference velocity RMS over the last minute" xs={live.history.map((_, i) => i - (live.history.length - 1))} series={{ x: live.history, y: [], z: [] }} shown={ONLY_X} unit="s" />
          </div>
        </section>
      )}
      {running && mode === 'record' && progress && progress.duration_s !== null && (
        <div className="vz-progress">
          <span>{progress.samples} readings</span>
          <progress value={progress.elapsed_s} max={progress.duration_s} aria-label="Recording progress" />
        </div>
      )}
      {result && (
        <>
          <p className="vz-note vz-note--info" role="status">
            Stored as reading {result.id}. Now measure the same machine with the GY-521 on the Measure page, then look at the table below.
          </p>
          <div className="vz-grid vz-grid--stats">
            <Stat title="Velocity RMS, mean" value={num(result.mean_mms)} unit="mm/s" />
            <Stat title="Smallest second" value={num(result.min_mms)} unit="mm/s" />
            <Stat title="Largest second" value={num(result.max_mms)} unit="mm/s" />
            <Stat title="Readings" value={String(result.samples)} unit="" note={`${num(result.volts_mean, 3)} V mean`} />
          </div>
          {result.out_of_range && (
            <p className="vz-note vz-note--bad" role="alert">
              Some readings were outside 0–5 V, so this is probably not the sensor&apos;s output. Check the signal wire, the ground, the sensor supply and the ADS1115 channel (AIN0).
            </p>
          )}
        </>
      )}
      {readings.error ? <ErrorNote error={readings.error} retry={readings.reload} /> : <Readings readings={readings.data ?? []} reload={readings.reload} />}
    </section>
  );
}
