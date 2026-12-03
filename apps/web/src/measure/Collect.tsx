import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../api/client';
import { useApi } from '../hooks';
import type { CollectProgress } from './api';
import { useMeasure } from './context';
import { clock, shortDate, withCsv } from './format';
import { RecordingPreview } from './RecordingPreview';
import { ErrorNote, PageHeader } from './Shell';
import { COLLECT_LABELS, type CollectFile, type CollectHandle, type CollectLabel } from './types';

const LABEL_STYLE: Record<CollectLabel, { bg: string; ink: string; bar: string }> = {
  NORMAL: { bg: '#E7EDFF', ink: '#1F4FD8', bar: '#1F5BFF' },
  UNBALANCE: { bg: '#0F1B33', ink: '#FFFFFF', bar: '#0F1B33' },
  LOOSENESS: { bg: '#FBF3D9', ink: '#7A5B00', bar: '#C9A227' },
  OTHERS: { bg: '#EEF1F6', ink: '#3A4358', bar: '#C3CAD6' },
};
const LOW_COUNT = 5;
const idOf = (f: CollectFile) => `${f.filename}#${f.sampleId}`;
// NOISE is picked like a label, but records a noise profile (motor off) instead of a training CSV.
const CHOICES = [...COLLECT_LABELS, 'NOISE'] as const;

type Phase = 'idle' | 'preparing' | 'ready' | 'recording' | 'done';
const STEPS = ['Prepare sensor', 'Record', 'Check file'];

export function Collect() {
  const measure = useMeasure();
  const profile = useApi(() => measure.profile(), [measure]);
  const mach = useApi(() => measure.collectMachines(), [measure]);
  const over = useApi(() => measure.collectOverview(), [measure]);
  const [machineId, setMachineId] = useState('');
  const [duration, setDuration] = useState('60');
  const [filename, setFilename] = useState('');
  const [choice, setChoice] = useState<(typeof CHOICES)[number]>('NORMAL');
  const noise = choice === 'NOISE';
  const label: CollectLabel = choice === 'NOISE' ? 'NORMAL' : choice; // not sent for a noise recording
  const [phase, setPhase] = useState<Phase>('idle');
  const [progress, setProgress] = useState<CollectProgress | null>(null);
  const [done, setDone] = useState<CollectFile | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const handle = useRef<CollectHandle | null>(null);
  const [selected, setSelected] = useState<string[]>([]);
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<ApiError | null>(null);

  useEffect(() => () => handle.current?.cancel(), []);

  if (profile.data && profile.data.role !== 'super_admin') {
    return (
      <>
        <PageHeader title="Data collection" subtitle="Record X/Y/Z signals to CSV files with a machine-condition label, for training 1D-CNN and XGBoost" />
        <p className="vz-note vz-note--bad" role="alert">
          This page is for Super admins only
        </p>
      </>
    );
  }

  const machines = mach.data ?? [];
  const mid = machineId || machines[0]?.id || '';
  const machineName = machines.find((m) => m.id === mid)?.name;
  const secs = Math.round(Number(duration));
  const minSecs = noise ? 20 : 5; // a noise profile needs at least 20 s
  const valid = Number.isFinite(secs) && secs >= minSecs && secs <= 600;
  const name = noise ? 'noise' : filename.trim() || `${label.toLowerCase()}_${mid || 'machine'}`;

  const reset = () => {
    handle.current?.cancel();
    setPhase('idle');
    setProgress(null);
    setDone(null);
    setError(null);
  };

  const act = () => {
    setError(null);
    if (phase === 'done') return reset();
    if (phase === 'ready') {
      handle.current?.record().catch((e) => {
        setError(e instanceof ApiError ? e : new ApiError('network', 0, String(e)));
      });
      return;
    }
    if (phase !== 'idle') return;
    setPhase('preparing');
    try {
      handle.current = measure.startCollect(
        { machineId: mid, machineName, durationSec: secs, filename: name, label, noise },
        {
          onState: (s) => setPhase(s === 'waiting' ? 'ready' : s === 'calibrating' ? 'preparing' : 'recording'),
          onProgress: setProgress,
          onDone: (f) => {
            setDone(f);
            setPhase('done');
            over.reload();
          },
          onError: (e) => {
            setError(e);
            setPhase('idle');
          },
        },
      );
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError('network', 0, String(e)));
      setPhase('idle');
    }
  };

  const files = over.data?.files ?? [];
  const latest = done ?? files[0];
  const chosen = files.filter((f) => selected.includes(idOf(f)));
  const busy = deleting || (phase !== 'idle' && phase !== 'done'); // the recorder is writing these files
  const choose = (ids: string[]) => {
    setSelected(ids);
    setConfirming(false);
    setDeleteError(null);
  };
  const removeChosen = async () => {
    setDeleting(true);
    setDeleteError(null);
    try {
      for (const f of chosen) {
        await measure.deleteRecording(f);
        if (done && idOf(done) === idOf(f)) reset();
      }
      setSelected([]);
    } catch (e) {
      setDeleteError(e instanceof ApiError ? e : new ApiError('network', 0, String(e)));
    } finally {
      setConfirming(false);
      setDeleting(false);
      over.reload();
    }
  };

  const stepNow = phase === 'idle' || phase === 'preparing' ? 0 : phase === 'ready' ? 1 : phase === 'recording' ? 2 : 3;
  const total = over.data ? Object.values(over.data.counts).reduce((a, b) => a + b, 0) : 0;
  const maxCount = over.data ? Math.max(1, ...Object.values(over.data.counts)) : 1;
  const low = over.data ? COLLECT_LABELS.filter((l) => over.data!.counts[l] < LOW_COUNT) : [];
  const lowText = low.length ? `${low.join(', ')} ${low.length > 1 ? 'have' : 'has'} few files (< ${LOW_COUNT}). The models may predict ${low.length > 1 ? 'these classes' : 'this class'} poorly.` : null;
  const hint = { idle: 'Set up, then press Start', preparing: 'Preparing the sensor · keep the motor off and the sensor still (about 3 s)', ready: noise ? 'Sensor ready · keep the motor off, then press Record' : 'Sensor ready · turn the motor on, then press Record', recording: 'Recording · do not move the sensor', done: 'Done · the file is ready for training' }[phase];
  const actLabel = { idle: 'Start', preparing: 'Preparing…', ready: 'Record', recording: 'Recording…', done: 'Collect another file' }[phase];

  return (
    <>
      <PageHeader title="Data collection" subtitle="Record X/Y/Z signals to CSV files with a machine-condition label, for training 1D-CNN and XGBoost">
        <span className="vz-tag vz-tag--gold">Super admin only</span>
      </PageHeader>
      {measure.mode === 'mock' && (
        <p className="vz-note vz-note--info" role="note">
          Demo mode: no real files are written. Times and sizes are simulated.
        </p>
      )}
      {mach.error && <ErrorNote error={mach.error} retry={mach.reload} />}
      {over.error && !mach.error && <ErrorNote error={over.error} retry={over.reload} />}

      <section className="vz-split">
        <div className="vz-card vz-grow vz-form">
          <h2>Recording setup</h2>
          <div className="vz-fieldset vz-fieldset--row">
            <label>
              Machine
              <select value={mid} onChange={(e) => setMachineId(e.target.value)} disabled={phase !== 'idle'}>
                {machines.length === 0 && <option value="">No machine</option>}
                {machines.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Duration (seconds)
              <input type="number" min="5" max="600" value={duration} onChange={(e) => setDuration(e.target.value)} disabled={phase !== 'idle'} placeholder="10" />
            </label>
            <label>
              File name
              <input value={filename} onChange={(e) => setFilename(e.target.value)} disabled={phase !== 'idle' || noise} placeholder="vibration_data.csv" />
              <small>{noise ? 'NOISE writes no CSV file' : `.csv is added automatically → ${withCsv(name)}`}</small>
            </label>
          </div>
          <div className="vz-field">
            <span id="vz-label">Machine condition label</span>
            <div className="vz-chips" role="group" aria-labelledby="vz-label">
              {CHOICES.map((l) => (
                <button type="button" key={l} className="vz-chip" aria-pressed={choice === l} onClick={() => setChoice(l)} disabled={phase !== 'idle'}>
                  {l}
                </button>
              ))}
            </div>
            <small className="vz-hint">
              {noise
                ? 'NOISE records the sensor with the motor off (at least 20 seconds). No CSV is written. The noise profile reduces noise in later recordings and live measurements. Do it once per installed sensor.'
                : 'One label per machine condition, e.g. a 100 g weight on the fan blade = UNBALANCE'}
            </small>
          </div>

          <div className="vz-run">
            <ol className="vz-steps" aria-label="Steps">
              {STEPS.map((s, i) => {
                const state = i < stepNow ? 'done' : i === stepNow ? 'now' : 'todo';
                return (
                  <li key={s} className={`vz-step vz-step--${state}`} aria-current={state === 'now' ? 'step' : undefined}>
                    <span aria-hidden="true">{state === 'done' ? '✓' : i + 1}</span>
                    {s}
                    <span className="vz-sr">{state === 'done' ? ' (done)' : state === 'now' ? ' (in progress)' : ''}</span>
                  </li>
                );
              })}
            </ol>
            <div className="vz-row">
              <button type="button" className="vz-btn vz-btn--primary" onClick={act} disabled={(phase === 'idle' && !valid) || phase === 'preparing' || phase === 'recording'}>
                {actLabel}
              </button>
              {phase !== 'idle' && phase !== 'done' && (
                <button type="button" className="vz-btn" onClick={reset}>
                  Stop
                </button>
              )}
              <span className="vz-hint" role="status">
                {phase === 'idle' && !valid ? `Set a duration of ${minSecs}–600 seconds` : hint}
              </span>
            </div>
            {error && <ErrorNote error={error} />}
            {phase === 'recording' && progress && (
              <div className="vz-progress">
                <div>
                  <span>Recording</span>
                  <span>
                    {progress.doneSec} / {progress.totalSec} s · {progress.mb.toFixed(1)} MB
                  </span>
                </div>
                <progress max={progress.totalSec} value={progress.doneSec} aria-label="Recording progress" />
              </div>
            )}
            {phase === 'done' && !done && (
              <p className="vz-note vz-note--info" role="status">
                Noise profile saved. It is applied automatically to later recordings and live measurements.
              </p>
            )}
            {phase === 'done' && done && (
              <p className="vz-note vz-note--info" role="status">
                File checked: <b>{done.filename}</b> · {done.sizeMb} MB · {done.rows.toLocaleString('en-US')} rows
              </p>
            )}
          </div>
        </div>

        <div className="vz-col">
          <div className="vz-card">
            <h2>Training data on hand</h2>
            <p className="vz-hint">Files per label · {total} files</p>
            {over.data && (
              <ul className="vz-counts">
                {COLLECT_LABELS.map((l) => (
                  <li key={l}>
                    <b>{l}</b>
                    <span className="vz-bar" aria-hidden="true">
                      <i style={{ width: `${(over.data!.counts[l] / maxCount) * 100}%`, background: LABEL_STYLE[l].bar }} />
                    </span>
                    <span>{over.data!.counts[l]}</span>
                  </li>
                ))}
              </ul>
            )}
            {lowText && <p className="vz-note vz-note--warn">{lowText}</p>}
          </div>
          <div className="vz-card">
            <h2>How it works</h2>
            <ol className="vz-help">
              <li>Press “Start”. The system prepares the sensor.</li>
              <li>Run the motor steadily, then press “Record”.</li>
              <li>Wait for the duration to finish. The system checks the file is complete and readable.</li>
            </ol>
          </div>
        </div>
      </section>

      {latest && <RecordingPreview key={idOf(latest)} file={latest} />}

      <section className="vz-card vz-table-card" aria-labelledby="vz-files">
        <div className="vz-card__head">
          <h2 id="vz-files">Recent files</h2>
          <div className="vz-row">
            <button type="button" className="vz-btn" disabled={busy || chosen.length === 0} onClick={() => setConfirming(true)}>
              Delete selected ({chosen.length})
            </button>
            {measure.collectArchiveUrl ? (
            <a className="vz-btn" href={measure.collectArchiveUrl} download>
              Download all (.zip)
            </a>
          ) : (
            <button type="button" className="vz-btn" disabled title="Demo mode has no real files">
              Download all (.zip)
            </button>
          )}
          </div>
        </div>
        {(confirming || deleteError) && (
          <div className="vz-inline">
            {confirming && (
              <div className="vz-note vz-note--warn">
                <span>
                  Delete {chosen.length} {chosen.length > 1 ? 'recordings' : 'recording'}: {chosen.map((f) => f.filename).join(', ')}? This cannot be undone.
                </span>
                <div className="vz-row">
                  <button type="button" className="vz-btn vz-btn--primary" disabled={busy} onClick={() => void removeChosen()}>
                    Yes, delete
                  </button>
                  <button type="button" className="vz-btn" disabled={deleting} onClick={() => setConfirming(false)}>
                    Cancel
                  </button>
                </div>
              </div>
            )}
            {deleteError && <ErrorNote error={deleteError} />}
          </div>
        )}
        <div className="vz-scroll">
          <table className="vz-table">
            <thead>
              <tr>
                <th scope="col">
                  <label className="vz-tick">
                    <input type="checkbox" aria-label="Select all recordings" checked={files.length > 0 && chosen.length === files.length} disabled={busy || files.length === 0} onChange={(e) => choose(e.target.checked ? files.map(idOf) : [])} />
                  </label>
                </th>
                <th scope="col">File</th>
                <th scope="col">Label</th>
                <th scope="col">Machine</th>
                <th scope="col">Duration</th>
                <th scope="col">Rows</th>
                <th scope="col">Size</th>
                <th scope="col">Time</th>
              </tr>
            </thead>
            <tbody>
              {files.map((f) => (
                <tr key={idOf(f)}>
                  <td>
                    <label className="vz-tick">
                      <input
                        type="checkbox"
                        aria-label={`Select ${f.filename} recorded ${shortDate(f.at)} ${clock(f.at)}`}
                        checked={selected.includes(idOf(f))}
                        disabled={busy}
                        onChange={(e) => choose(e.target.checked ? [...selected, idOf(f)] : selected.filter((x) => x !== idOf(f)))}
                      />
                    </label>
                  </td>
                  <td className="vz-mono">{f.filename}</td>
                  <td>
                    <span className="vz-pill vz-pill--sm" style={{ background: LABEL_STYLE[f.label].bg, color: LABEL_STYLE[f.label].ink }}>
                      {f.label}
                    </span>
                  </td>
                  <td>{f.machineName}</td>
                  <td>{f.durationSec} s</td>
                  <td>{f.rows.toLocaleString('en-US')}</td>
                  <td>{f.sizeMb} MB</td>
                  <td>
                    {shortDate(f.at)} {clock(f.at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {over.data && over.data.files.length === 0 && <p className="vz-empty">No files recorded yet</p>}
        </div>
      </section>
    </>
  );
}
