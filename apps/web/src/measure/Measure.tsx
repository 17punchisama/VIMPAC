import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../api/client';
import { useApi } from '../hooks';
import { AXIS_COLOR, SpectrumChart, WaveformChart, ZoneBar, ZonePill, type AxisKey } from './charts';
import { useMeasure } from './context';
import { download, mmss } from './format';
import { BASE_LABEL, baseMatters, classText, isoLimits, standardText, zoneOf, zoneRows, ZONES, type Base } from './iso';
import { ErrorNote, PageHeader } from './Shell';
import { verdictOf } from './causes';
import type { LiveFrame, LiveHandle, MachineSetup, Session } from './types';

interface Form {
  pre: string;
  name: string;
  id: string;
  kw: string;
  base: Base;
  rpm: string;
  hz: string;
  custom: string;
}
const EMPTY: Form = { pre: '', name: '', id: '', kw: '', base: 'rigid', rpm: '', hz: '', custom: '' };

const posNum = (s: string): number | null => {
  const n = parseFloat(s);
  return Number.isFinite(n) && n > 0 ? n : null;
};

export function toSetup(f: Form): MachineSetup | null {
  const kw = posNum(f.kw);
  if (!f.name.trim() || !f.id.trim() || kw === null) return null;
  return { name: f.name.trim(), id: f.id.trim(), kw, base: f.base, rpm: posNum(f.rpm), supplyHz: posNum(f.hz), customLimit: posNum(f.custom) };
}

type Phase = { name: 'setup' } | { name: 'live'; setup: MachineSetup } | { name: 'saved'; setup: MachineSetup; session: Session };

/** Text of an optional positive number field: '' for none. */
const numText = (n: number | null) => (n === null ? '' : String(n));

export function Measure() {
  const measure = useMeasure();
  const [phase, setPhase] = useState<Phase>({ name: 'setup' });

  return (
    <>
      <nav className="vz-crumb" aria-label="Breadcrumb">
        <a href="#/">Dashboard</a>
        <span aria-hidden="true">/</span>
        <span aria-current="page">Measure</span>
      </nav>
      {measure.mode === 'mock' && (
        <p className="vz-note vz-note--info" role="note">
          Demo mode: the signal and predictions are simulated. Nothing is read from the sensor.
        </p>
      )}
      {phase.name === 'setup' && <Setup onStart={(setup) => setPhase({ name: 'live', setup })} />}
      {phase.name === 'live' && <Live setup={phase.setup} onSaved={(session, setup) => setPhase({ name: 'saved', setup, session })} onBack={() => setPhase({ name: 'setup' })} />}
      {phase.name === 'saved' && <Saved setup={phase.setup} session={phase.session} onAgain={() => setPhase({ name: 'setup' })} />}
    </>
  );
}

function Setup({ onStart }: { onStart: (s: MachineSetup) => void }) {
  const measure = useMeasure();
  const hist = useApi(() => measure.history(), [measure]);
  const [f, setF] = useState<Form>(EMPTY);
  const [err, setErr] = useState(false);
  const set = (k: keyof Form) => (e: { target: { value: string } }) => {
    setF((p) => ({ ...p, [k]: e.target.value }));
    setErr(false);
  };
  const kw = posNum(f.kw);
  const custom = posNum(f.custom);
  const limits = isoLimits(kw ?? 0, f.base);
  const baseUnused = kw !== null && !baseMatters(kw);

  return (
    <>
      <PageHeader title="New measurement" subtitle="Enter the machine details first. They pick the ISO limits and draw the motor frequency lines." />
      <section className="vz-split">
        <form
          className="vz-card vz-grow vz-form"
          onSubmit={(e) => {
            e.preventDefault();
            const setup = toSetup(f);
            if (!setup) return setErr(true);
            onStart(setup);
          }}
          noValidate
        >
          <div className="vz-field">
            <span>Machines measured before (tap to reuse their details)</span>
            {hist.error && <ErrorNote error={hist.error} retry={hist.reload} />}
            <div className="vz-chips">
              {(hist.data ?? []).map(({ machine: m }) => (
                <button
                  type="button"
                  key={m.id}
                  className="vz-chip"
                  aria-pressed={f.pre === m.id}
                  onClick={() => {
                    setF({ pre: m.id, name: m.name, id: m.id, kw: String(m.kw), base: m.base, rpm: m.rpm ? String(m.rpm) : '', hz: m.supplyHz ? String(m.supplyHz) : '', custom: m.customLimit ? String(m.customLimit) : '' });
                    setErr(false);
                  }}
                >
                  {m.name} · {m.id}
                </button>
              ))}
              <button type="button" className="vz-chip" aria-pressed={f.pre === 'new'} onClick={() => setF({ ...EMPTY, pre: 'new' })}>
                + New machine
              </button>
            </div>
          </div>

          <fieldset className="vz-fieldset">
            <legend>1. Machine</legend>
            <label>
              Machine name *<input value={f.name} onChange={set('name')} placeholder="e.g. Water pump motor 1" />
            </label>
            <label>
              Machine ID *<input value={f.id} onChange={set('id')} placeholder="e.g. MTR-C" />
            </label>
          </fieldset>

          <fieldset className="vz-fieldset">
            <legend>2. Motor</legend>
            <label>
              Motor power (kW) *<input type="number" inputMode="decimal" min="0" step="any" value={f.kw} onChange={set('kw')} placeholder="e.g. 7.5" />
            </label>
            <div className="vz-field">
              <span id="vz-base">Base type *</span>
              <div className="vz-seg" role="group" aria-labelledby="vz-base">
                {(['rigid', 'flex'] as Base[]).map((b) => (
                  <button type="button" key={b} aria-pressed={!baseUnused && f.base === b} disabled={baseUnused} onClick={() => setF((p) => ({ ...p, base: b }))}>
                    {b === 'rigid' ? 'Rigid base' : 'Flexible base'}
                  </button>
                ))}
              </div>
              {baseUnused && <small className="vz-hint">Not used up to 15 kW: ISO 10816-1 Class I has one set of limits</small>}
            </div>
            <label>
              Speed (rpm)<input type="number" inputMode="decimal" min="0" step="any" value={f.rpm} onChange={set('rpm')} placeholder="e.g. 895" />
            </label>
            <label>
              Supply / inverter frequency (Hz)<input type="number" inputMode="decimal" min="0" step="any" value={f.hz} onChange={set('hz')} placeholder="e.g. 50" />
            </label>
            <label>
              Custom limit (mm/s)<input type="number" inputMode="decimal" min="0" step="any" value={f.custom} onChange={set('custom')} placeholder="Blank = use ISO" />
            </label>
            <p className="vz-hint">rpm draws the 1× and 2× lines · supply frequency draws the 2× supply line · you can measure without them</p>
          </fieldset>

          {err && (
            <p className="vz-note vz-note--bad" role="alert">
              Enter the name, machine ID and motor power before starting
            </p>
          )}
          <div className="vz-row">
            <button type="submit" className="vz-btn vz-btn--primary">
              Start measuring
            </button>
            <span className="vz-hint">Hold the sensor still for the first 3 seconds so it can level against gravity</span>
          </div>
        </form>

        <aside className="vz-card vz-side-card" aria-label="Limits in use">
          <h2>Limits in use</h2>
          <p>{classText(kw, f.base, custom)}</p>
          <ul className="vz-zones">
            {zoneRows(limits, custom).map((z) => (
              <li key={z.z}>
                {z.zone ? <ZonePill zone={z.zone} text={z.z} /> : <span className="vz-pill vz-pill--plain">{z.z}</span>}
                <span>{z.desc}</span>
                <b>{z.range}</b>
              </li>
            ))}
          </ul>
          <p className="vz-hint">The MPU-6050 measures roughly 10–200 Hz. Zones are a reference, not an ISO 20816 certification.</p>
        </aside>
      </section>
    </>
  );
}

function DiagnosisSummary({ frame }: { frame: LiveFrame }) {
  const v = verdictOf(frame.cnn, frame.xgb);
  const text =
    v.kind === 'agree' ? 'Both models agree' : v.kind === 'disagree' ? 'Models disagree' : v.kind === 'single' ? `Only ${v.from[0]}` : 'No prediction yet';
  return (
    <div className="vz-card vz-pred">
      <div className="vz-card__head">
        <h3>Fault diagnosis</h3>
      </div>
      <p className="vz-pred__top">
        <strong>{v.label ?? '—'}</strong> {v.label && <span>{Math.round(v.confidence * 100)}% confident</span>}
      </p>
      <p className="vz-hint">{text}</p>
      <a className="vz-btn" href="#/diagnosis">
        Open full diagnosis
      </a>
    </div>
  );
}

/** rpm and supply frequency can change while measuring (e.g. an inverter speed step) without starting over. */
function MotorFrequencies({ setup, onApply }: { setup: MachineSetup; onApply: (rpm: number | null, supplyHz: number | null) => Promise<void> }) {
  const [rpm, setRpm] = useState(numText(setup.rpm));
  const [hz, setHz] = useState(numText(setup.supplyHz));
  const [state, setState] = useState<{ kind: 'idle' | 'busy' | 'done' } | { kind: 'error'; text: string }>({ kind: 'idle' });
  const bad = (v: string) => v.trim() !== '' && posNum(v) === null;
  const changed = posNum(rpm) !== setup.rpm || posNum(hz) !== setup.supplyHz;

  return (
    <form
      className="vz-form vz-motor-form"
      aria-label="Motor frequencies"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        if (bad(rpm) || bad(hz)) return setState({ kind: 'error', text: 'Enter positive numbers, or leave blank' });
        setState({ kind: 'busy' });
        onApply(posNum(rpm), posNum(hz)).then(
          () => setState({ kind: 'done' }),
          (err: unknown) => setState({ kind: 'error', text: err instanceof ApiError ? err.message : String(err) }),
        );
      }}
    >
      <div className="vz-fieldset vz-fieldset--row">
        <label>
          Speed (rpm)
          <input type="number" inputMode="decimal" min="0" step="any" value={rpm} onChange={(e) => {
              setRpm(e.target.value);
              setState({ kind: 'idle' });
            }} placeholder="none" />
        </label>
        <label>
          Supply (Hz)
          <input type="number" inputMode="decimal" min="0" step="any" value={hz} onChange={(e) => {
              setHz(e.target.value);
              setState({ kind: 'idle' });
            }} placeholder="none" />
        </label>
      </div>
      <div className="vz-row">
        <button type="submit" className="vz-btn" disabled={state.kind === 'busy' || !changed}>
          {state.kind === 'busy' ? 'Applying…' : 'Apply while measuring'}
        </button>
        <span className={state.kind === 'error' ? 'vz-tone--bad' : 'vz-hint'} role="status">
          {state.kind === 'error' ? state.text : state.kind === 'done' ? 'Updated. The lines move from the next second.' : 'No restart needed'}
        </span>
      </div>
    </form>
  );
}

function Live({ setup: initial, onSaved, onBack }: { setup: MachineSetup; onSaved: (s: Session, setup: MachineSetup) => void; onBack: () => void }) {
  const measure = useMeasure();
  // the setup in use; rpm / supply can change while measuring (the live session keeps running)
  const [setup, setSetup] = useState(initial);
  const [frame, setFrame] = useState<LiveFrame | null>(null);
  const [shown, setShown] = useState<Record<AxisKey, boolean>>({ x: true, y: true, z: true });
  const [paused, setPaused] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [saving, setSaving] = useState(false);
  const pausedRef = useRef(false);
  const handle = useRef<LiveHandle | null>(null);
  const chartRef = useRef<HTMLDivElement>(null);
  const lastFrame = useRef<LiveFrame | null>(null);
  pausedRef.current = paused;

  useEffect(() => {
    try {
      handle.current = measure.startLive(
        setup,
        (f) => {
          lastFrame.current = f;
          if (!pausedRef.current) setFrame(f);
        },
        (e) => setError(e),
      );
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError('network', 0, String(e)));
    }
    return () => handle.current?.cancel();
  }, [measure, initial]);

  const applyMotor = async (rpm: number | null, supplyHz: number | null) => {
    if (!handle.current) throw new ApiError('http', 409, 'Live measurement is not running. Start again.', 'not_running');
    await handle.current.update(rpm, supplyHz);
    setSetup((p) => ({ ...p, rpm, supplyHz }));
  };

  if (error) {
    return (
      <>
        <ErrorNote error={error} />
        <div className="vz-row">
          <button type="button" className="vz-btn" onClick={onBack}>
            Back to setup
          </button>
        </div>
      </>
    );
  }
  if (!frame) return <p role="status">Levelling the sensor against gravity. Hold it still…</p>;

  const limits = isoLimits(setup.kw, setup.base);
  const custom = setup.customLimit;
  const zone = zoneOf(frame.level, limits);
  const over = custom !== null && frame.level >= custom;
  const zoneInfo = ZONES[zone];

  const finish = async () => {
    if (!handle.current) return;
    setSaving(true);
    const s = handle.current.finish();
    try {
      await measure.registerMachine(setup);
      await measure.saveSession(s);
      onSaved(s, setup);
    } catch (e) {
      setSaving(false);
      setError(e instanceof ApiError ? e : new ApiError('network', 0, String(e)));
    }
  };

  const savePicture = () => {
    const svg = chartRef.current?.querySelector('svg');
    if (svg) download(`${setup.id}-${Date.now()}.svg`, new XMLSerializer().serializeToString(svg), 'image/svg+xml;charset=utf-8');
  };

  const stats: [string, string, string][] = [
    ['X RMS', frame.rms.x.toFixed(2), 'mm/s'],
    ['Y RMS', frame.rms.y.toFixed(2), 'mm/s'],
    ['Z RMS', frame.rms.z.toFixed(2), 'mm/s'],
    ['X displacement', frame.displacement.x.toFixed(1), 'µm p-p'],
    ['Y displacement', frame.displacement.y.toFixed(1), 'µm p-p'],
    ['Z displacement', frame.displacement.z.toFixed(1), 'µm p-p'],
    ['Min, 20 s', frame.min20.toFixed(2), 'mm/s'],
    ['Mean, 20 s', frame.mean20.toFixed(2), 'mm/s'],
    ['Max, 20 s', frame.max20.toFixed(2), 'mm/s'],
    ['Peak acceleration', frame.peakAccel.toFixed(1), 'm/s²'],
    ['Sensor read errors', frame.readErrorPct.toFixed(1), '%'],
  ];
  const axes = (['x', 'y', 'z'] as AxisKey[]).map((k) => ({ k, n: k.toUpperCase() }));
  const strongest = (['x', 'y', 'z'] as AxisKey[]).reduce((a, b) => (frame.rms[a] >= frame.rms[b] ? a : b)).toUpperCase();

  return (
    <>
      <header className="vz-head vz-head--live">
        <div>
          <h1>
            {setup.name} {custom !== null ? <span className={`vz-pill ${over ? 'vz-pill--bad' : 'vz-pill--ok'}`}>{over ? 'Over limit' : 'Pass'}</span> : <ZonePill zone={zone} />}{' '}
            <span className="vz-live">
              <i className="vz-dot vz-dot--live" aria-hidden="true" /> {paused ? 'Frozen' : 'Measuring live'} · {mmss(frame.elapsedSec)}
            </span>
          </h1>
          <p>
            {setup.id} · {setup.kw} kW{baseMatters(setup.kw) && ` · ${BASE_LABEL[setup.base]}`} · {setup.rpm ?? '—'} rpm · supply {setup.supplyHz ?? '—'} Hz
          </p>
        </div>
        <div className="vz-head__actions">
          <button type="button" className="vz-btn" onClick={() => setPaused((p) => !p)} aria-pressed={paused}>
            {paused ? 'Resume view' : 'Freeze view'}
          </button>
          <button type="button" className="vz-btn" onClick={savePicture}>
            Save picture
          </button>
          <button type="button" className="vz-btn vz-btn--primary" onClick={() => void finish()} disabled={saving}>
            Finish and save
          </button>
        </div>
      </header>

      <section className="vz-split vz-split--3">
        <div className="vz-card vz-grow">
          <h2>Reference vibration level (strongest axis: {strongest})</h2>
          <div className="vz-level">
            <div>
              <strong style={{ color: custom !== null ? undefined : zoneInfo.ink }}>{custom !== null ? (over ? 'Over limit' : 'Within limit') : `Zone ${zone}`}</strong>
              <span>{custom !== null ? `Custom limit ${custom} mm/s` : zoneInfo.hint}</span>
            </div>
            <div>
              <b>{frame.level.toFixed(2)}</b> <small>mm/s RMS</small>
            </div>
          </div>
          <ZoneBar value={frame.level} limits={limits} />
          <p className="vz-hint">
            1 s RMS over 10–200 Hz · {standardText(setup.kw, setup.base)} ({limits.join(' / ')} mm/s) · reference only, not an ISO certification
          </p>
        </div>
        <DiagnosisSummary frame={frame} />
      </section>

      <p className={`vz-note ${frame.clipping || frame.readErrorPct > 2 ? 'vz-note--bad' : 'vz-note--info'}`} role="status">
        {frame.clipping ? 'Signal is clipping at the ±2 g limit' : frame.readErrorPct > 2 ? 'Frequent sensor read errors. Check the wiring and connection.' : `Sensor OK (0x68) · read errors ${frame.readErrorPct.toFixed(1)}% · no clipping (±2 g)`}
      </p>

      <section className="vz-grid vz-grid--stats" aria-label="Statistics">
        {stats.map(([l, v, u]) => (
          <div className="vz-card vz-stat" key={l}>
            <span>{l}</span>
            <strong>
              {v} <small>{u}</small>
            </strong>
          </div>
        ))}
      </section>
      <p className="vz-hint">Displacement is peak-to-peak over the last 3 s, from double integration of 10–200 Hz. Slower movement below 10 Hz is not included.</p>

      <section className="vz-card" ref={chartRef}>
        <div className="vz-card__head">
          <div>
            <h2>Vibration velocity (mm/s)</h2>
            <p>Last 3 seconds · axes levelled against gravity</p>
          </div>
          <div className="vz-seg vz-seg--axes" role="group" aria-label="Axes shown">
            {axes.map(({ k, n }) => (
              <button type="button" key={k} aria-pressed={shown[k]} onClick={() => setShown((p) => ({ ...p, [k]: !p[k] }))}>
                <i style={{ background: AXIS_COLOR[k] }} aria-hidden="true" /> Axis {n}
              </button>
            ))}
          </div>
        </div>
        {paused && <p className="vz-hint">The view is frozen. The sensor keeps measuring in the background.</p>}
        <WaveformChart frame={frame} shown={shown} />
      </section>

      <section className="vz-split">
        <div className="vz-card vz-grow">
          <div className="vz-card__head">
            <div>
              <h2>Spectrum (mm/s)</h2>
              <p>Dashed lines are the motor frequencies you entered</p>
            </div>
          </div>
          <SpectrumChart frame={frame} shown={shown} peaks={frame.peaks} />
        </div>
        <div className="vz-card vz-side-card">
          <h2>Vibration at motor frequencies</h2>
          <MotorFrequencies setup={setup} onApply={applyMotor} />
          <table className="vz-table vz-table--compact">
            <thead>
              <tr>
                <th scope="col">Frequency</th>
                <th scope="col">Hz</th>
                <th scope="col">X</th>
                <th scope="col">Y</th>
                <th scope="col">Z</th>
              </tr>
            </thead>
            <tbody>
              {frame.peaks.map((p) => (
                <tr key={p.label}>
                  <th scope="row">{p.label}</th>
                  <td>{p.hz.toFixed(1)}</td>
                  <td>{p.x.toFixed(2)}</td>
                  <td>{p.y.toFixed(2)}</td>
                  <td>{p.z.toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="vz-hint">
            {frame.cnn?.label === 'Unbalance'
              ? 'A dominant 1× peak that grows with added weight is typical of unbalance. The 2× supply peak is normal electrical vibration of the motor.'
              : 'Compare the 1×, 2× and 2× supply peaks with this machine’s normal values to see whether any frequency has grown.'}
          </p>
        </div>
      </section>
    </>
  );
}

function Saved({ setup, session, onAgain }: { setup: MachineSetup; session: Session; onAgain: () => void }) {
  const zone = zoneOf(session.rms, isoLimits(setup.kw, setup.base));
  return (
    <section className="vz-card vz-saved" role="status">
      <h1>Measurement saved</h1>
      <p>
        {setup.name} ({setup.id}) · Zone {zone} · {session.rms.toFixed(2)} mm/s{session.cnn ? ` · predicted ${session.cnn.label} ${Math.round(session.cnn.confidence * 100)}%` : ''} · measured for {mmss(session.durationSec)}
      </p>
      <div className="vz-row">
        <a className="vz-btn vz-btn--primary" href="#/history">
          View this machine’s history
        </a>
        <button type="button" className="vz-btn" onClick={onAgain}>
          Measure another machine
        </button>
      </div>
    </section>
  );
}
