import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../api/client';
import { useApi } from '../hooks';
import { useMeasure } from './context';
import { CAUSE_NOTES, CLASS_CODE, streak, verdictOf } from './causes';
import { mmss } from './format';
import { ErrorNote, PageHeader } from './Shell';
import { CLASS_NAMES, type ClassName, type LiveFrame, type LiveHandle, type MachineHistory, type MachineSetup, type Prediction } from './types';

type ModelName = '1D-CNN' | 'XGBoost';
const HISTORY_LEN = 30;
const pct = (v: number) => `${Math.round(v * 100)}%`;
const top = (p: Prediction) => CLASS_NAMES.reduce((a, b) => (p.probs[a] >= p.probs[b] ? a : b));

export function Diagnosis() {
  const measure = useMeasure();
  const hist = useApi(() => measure.history(), [measure]);
  const [setup, setSetup] = useState<MachineSetup | null>(null);

  return (
    <>
      <PageHeader title="Fault diagnosis" subtitle="Two models read the live vibration and name the most likely cause. Compare them side by side." />
      {measure.mode === 'mock' && (
        <p className="vz-note vz-note--info" role="note">
          Demo mode: the signal and both predictions are simulated. Nothing is read from the sensor.
        </p>
      )}
      {!setup ? (
        <Pick machines={hist.data} error={hist.error} reload={hist.reload} onStart={setSetup} />
      ) : (
        <Run setup={setup} onStop={() => setSetup(null)} />
      )}
    </>
  );
}

function Pick({ machines, error, reload, onStart }: { machines: MachineHistory[] | undefined; error: ApiError | null; reload: () => void; onStart: (s: MachineSetup) => void }) {
  return (
    <section className="vz-card vz-form">
      <div>
        <h2>Choose a machine</h2>
        <p className="vz-hint">Diagnosis runs on a machine you have measured before. Place the sensor, turn the motor on and pick it below. The first 3 seconds level the sensor against gravity.</p>
      </div>
      {error && <ErrorNote error={error} retry={reload} />}
      {!machines && !error && <p role="status">Loading…</p>}
      {machines && machines.length === 0 && (
        <p className="vz-empty">
          No machine has been measured yet. <a href="#/measure">Start a measurement</a> first to register one.
        </p>
      )}
      <div className="vz-chips">
        {(machines ?? []).map(({ machine: m }) => (
          <button type="button" key={m.id} className="vz-btn vz-btn--primary" onClick={() => onStart(m)}>
            Diagnose {m.name} · {m.id}
          </button>
        ))}
      </div>
    </section>
  );
}

interface Tick {
  at: number;
  cnn: ClassName | null;
  xgb: ClassName | null;
}

function Run({ setup, onStop }: { setup: MachineSetup; onStop: () => void }) {
  const measure = useMeasure();
  const [frame, setFrame] = useState<LiveFrame | null>(null);
  const [ticks, setTicks] = useState<Tick[]>([]);
  const [error, setError] = useState<ApiError | null>(null);
  const handle = useRef<LiveHandle | null>(null);

  useEffect(() => {
    try {
      handle.current = measure.startLive(
        setup,
        (f) => {
          setFrame(f);
          setTicks((t) => [...t, { at: f.elapsedSec, cnn: f.cnn ? f.cnn.label : null, xgb: f.xgb ? f.xgb.label : null }].slice(-HISTORY_LEN));
        },
        (e) => setError(e),
      );
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError('network', 0, String(e)));
    }
    return () => handle.current?.cancel();
  }, [measure, setup]);

  if (error) {
    return (
      <>
        <ErrorNote error={error} />
        <div className="vz-row">
          <button type="button" className="vz-btn" onClick={onStop}>
            Back
          </button>
        </div>
      </>
    );
  }
  if (!frame) return <p role="status">Levelling the sensor against gravity. Hold it still…</p>;

  const verdict = verdictOf(frame.cnn, frame.xgb);
  const note = verdict.label ? CAUSE_NOTES[verdict.label] : null;

  return (
    <>
      <header className="vz-head vz-head--live">
        <div>
          <h1>
            {setup.name}{' '}
            <span className="vz-live">
              <i className="vz-dot vz-dot--live" aria-hidden="true" /> Live · {mmss(frame.elapsedSec)}
            </span>
          </h1>
          <p>
            {setup.id} · {setup.kw} kW · {setup.rpm ?? '—'} rpm · supply {setup.supplyHz ?? '—'} Hz
          </p>
        </div>
        <div className="vz-head__actions">
          <button type="button" className="vz-btn" onClick={onStop}>
            Stop
          </button>
        </div>
      </header>

      <section className={`vz-verdict vz-verdict--${verdict.kind}`} aria-live="polite" aria-label="Diagnosis result">
        <div className="vz-verdict__mark" aria-hidden="true">
          {verdict.kind === 'agree' ? '✓' : verdict.kind === 'disagree' ? '≠' : verdict.kind === 'single' ? '1' : '…'}
        </div>
        <div>
          <p className="vz-verdict__kicker">
            {verdict.kind === 'agree' && 'Both models agree'}
            {verdict.kind === 'disagree' && 'The models disagree · treat this as uncertain'}
            {verdict.kind === 'single' && `Only ${verdict.from[0]} has a prediction`}
            {verdict.kind === 'none' && 'No prediction yet'}
          </p>
          <h2>{verdict.label ?? 'Waiting for the models…'}</h2>
          <p>
            {verdict.kind === 'agree' && `Average confidence ${pct(verdict.confidence)}. ${note?.summary ?? ''}`}
            {verdict.kind === 'disagree' && `${verdict.from[0]} is more confident (${pct(verdict.confidence)}), but the other model chose ${frame.cnn && verdict.from[0] === 'XGBoost' ? frame.cnn.label : frame.xgb?.label}. Keep measuring and compare with the peaks below.`}
            {verdict.kind === 'single' && `${pct(verdict.confidence)} confidence. ${note?.summary ?? ''} The other model has no result (no model file, or the signal is still too short).`}
            {verdict.kind === 'none' && 'The device has no model file loaded, or the signal is still too short (about 8–10 seconds are needed).'}
          </p>
        </div>
      </section>

      <section className="vz-split" aria-label="Model results">
        <ModelPanel name="1D-CNN" blurb="Learns patterns directly from the waveform" pred={frame.cnn} other={frame.xgb} />
        <ModelPanel name="XGBoost" blurb="Decides from engineered frequency features" pred={frame.xgb} other={frame.cnn} />
      </section>

      <section className="vz-card vz-table-card" aria-labelledby="vz-cmp">
        <div className="vz-card__head">
          <div>
            <h2 id="vz-cmp">Class-by-class comparison</h2>
            <p>Probability each model gives every condition. The ▲ marks each model’s top choice.</p>
          </div>
        </div>
        <div className="vz-scroll">
          <table className="vz-table">
            <thead>
              <tr>
                <th scope="col">Condition</th>
                <th scope="col">1D-CNN</th>
                <th scope="col">XGBoost</th>
                <th scope="col">Average</th>
              </tr>
            </thead>
            <tbody>
              {CLASS_NAMES.map((c) => {
                const a = frame.cnn?.probs[c];
                const b = frame.xgb?.probs[c];
                const avg = a !== undefined && b !== undefined ? (a + b) / 2 : (a ?? b);
                return (
                  <tr key={c}>
                    <th scope="row">{c}</th>
                    <td>{a === undefined ? '—' : <>{pct(a)} {frame.cnn && top(frame.cnn) === c && <span title="CNN top choice">▲</span>}</>}</td>
                    <td>{b === undefined ? '—' : <>{pct(b)} {frame.xgb && top(frame.xgb) === c && <span title="XGBoost top choice">▲</span>}</>}</td>
                    <td>{avg === undefined ? '—' : pct(avg)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="vz-card" aria-labelledby="vz-stab">
        <div className="vz-card__head">
          <div>
            <h2 id="vz-stab">Stability</h2>
            <p>The last {HISTORY_LEN} predictions, oldest on the left. A prediction that keeps flipping should not be trusted.</p>
          </div>
        </div>
        <Strip name="1D-CNN" labels={ticks.map((t) => t.cnn)} />
        <Strip name="XGBoost" labels={ticks.map((t) => t.xgb)} />
        <p className="vz-hint">N = Normal · U = Unbalance · L = Foundation looseness · O = Others · · = no prediction</p>
      </section>

      <section className="vz-split">
        <div className="vz-card vz-grow">
          <h2>Vibration at motor frequencies</h2>
          <p className="vz-hint">mm/s RMS per axis. A causal fault should show up here, not only in the models.</p>
          <div className="vz-scroll">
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
                {frame.peaks.length === 0 && (
                  <tr>
                    <td colSpan={5}>Enter rpm or supply frequency on the measurement page to see these lines.</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="vz-card vz-side-card">
          <h2>{verdict.label ? `If it is ${verdict.label}` : 'What to check'}</h2>
          {note ? (
            <>
              <p>
                <b>Typical sign:</b> {note.signature}
              </p>
              <ul className="vz-checks">
                {note.checks.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
            </>
          ) : (
            <p className="vz-hint">Suggested checks appear once a model returns a result.</p>
          )}
        </div>
      </section>

      <p className="vz-hint">
        These are likely causes, not confirmed faults. The models only know the four conditions they were trained on, and a model file trained on two classes can only answer Normal or Others. Confirm on the machine before acting.
      </p>
    </>
  );
}

function ModelPanel({ name, blurb, pred, other }: { name: ModelName; blurb: string; pred: Prediction | null; other: Prediction | null }) {
  if (!pred) {
    return (
      <div className="vz-card vz-pred vz-model">
        <div className="vz-card__head">
          <div>
            <h3>{name}</h3>
            <p>{blurb}</p>
          </div>
        </div>
        <p className="vz-hint">No prediction: the device has no model file for this model, or the signal is still too short.</p>
      </div>
    );
  }
  const differs = other !== null && other.label !== pred.label;
  return (
    <div className="vz-card vz-pred vz-model">
      <div className="vz-card__head">
        <div>
          <h3>{name}</h3>
          <p>{blurb}</p>
        </div>
        {differs && <span className="vz-tag">Differs from the other model</span>}
      </div>
      <p className="vz-pred__top">
        <strong>{pred.label}</strong> <span>{pct(pred.confidence)} confident</span>
      </p>
      <ul>
        {[...CLASS_NAMES]
          .sort((a, b) => pred.probs[b] - pred.probs[a])
          .map((c) => (
            <li key={c} className={c === pred.label ? 'is-top' : undefined}>
              <span>{c}</span>
              <span className="vz-bar" aria-hidden="true">
                <i style={{ width: pct(pred.probs[c]) }} />
              </span>
              <b>{pct(pred.probs[c])}</b>
            </li>
          ))}
      </ul>
    </div>
  );
}

function Strip({ name, labels }: { name: ModelName; labels: (ClassName | null)[] }) {
  const n = streak(labels);
  const last = labels[labels.length - 1];
  return (
    <div className="vz-strip">
      <b>{name}</b>
      <ol aria-label={`${name} recent predictions`}>
        {labels.map((l, i) => (
          <li key={i} className={`vz-cell vz-cell--${l ? CLASS_CODE[l] : 'none'}`} title={l ?? 'No prediction'}>
            <span aria-hidden="true">{l ? CLASS_CODE[l] : '·'}</span>
            <span className="vz-sr">{l ?? 'No prediction'}</span>
          </li>
        ))}
      </ol>
      <small>{last ? `${last} for ${n} in a row` : 'No prediction yet'}</small>
    </div>
  );
}
