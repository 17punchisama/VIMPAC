import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../api/client';
import type { CollectProgress } from './api';
import { useMeasure } from './context';
import { ErrorNote } from './Shell';
import type { CollectHandle } from './types';

type Phase = 'idle' | 'preparing' | 'ready' | 'recording' | 'done';
const STEPS = ['Prepare sensor', 'Record', 'Saved'];
const MIN_SECS = 20; // a noise profile needs at least 20 s
const MAX_SECS = 600;

/** Records the main sensor with the machine OFF and stores its noise profile (no CSV is written). */
export function NoiseProfile() {
  const measure = useMeasure();
  const [duration, setDuration] = useState('30');
  const [phase, setPhase] = useState<Phase>('idle');
  const [progress, setProgress] = useState<CollectProgress | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const handle = useRef<CollectHandle | null>(null);

  useEffect(() => () => handle.current?.cancel(), []);

  const secs = Math.round(Number(duration));
  const valid = Number.isFinite(secs) && secs >= MIN_SECS && secs <= MAX_SECS;

  const reset = () => {
    handle.current?.cancel();
    handle.current = null;
    setPhase('idle');
    setProgress(null);
    setError(null);
  };

  const act = () => {
    setError(null);
    if (phase === 'done') return reset();
    if (phase === 'ready') {
      handle.current?.record().catch((e) => setError(e instanceof ApiError ? e : new ApiError('network', 0, String(e))));
      return;
    }
    if (phase !== 'idle') return;
    setPhase('preparing');
    try {
      handle.current = measure.startCollect(
        { machineId: '', durationSec: secs, filename: 'noise', label: 'NORMAL', noise: true },
        {
          onState: (s) => setPhase(s === 'waiting' ? 'ready' : s === 'calibrating' ? 'preparing' : 'recording'),
          onProgress: setProgress,
          onDone: () => setPhase('done'),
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

  const stepNow = phase === 'idle' || phase === 'preparing' ? 0 : phase === 'ready' ? 1 : phase === 'recording' ? 1 : 2;
  const hint = {
    idle: 'Turn the motor off and keep the sensor still, then press Start',
    preparing: 'Preparing the sensor · keep the motor off and the sensor still (about 3 s)',
    ready: 'Sensor ready · keep the motor off, then press Record',
    recording: 'Recording · do not move the sensor',
    done: 'Noise profile saved',
  }[phase];
  const label = { idle: 'Start', preparing: 'Preparing…', ready: 'Record', recording: 'Recording…', done: 'Record again' }[phase];

  return (
    <section className="vz-card vz-form" aria-labelledby="vz-noise-h">
      <h2 id="vz-noise-h">Noise profile</h2>
      <p>
        Records the sensor with the motor off. The profile is subtracted from every later recording and live measurement, so the sensor&apos;s own noise is not read as vibration. Do it once per installed
        sensor, and again if the sensor is mounted differently. No CSV file is written.
      </p>
      <div className="vz-fieldset vz-fieldset--row">
        <label>
          Duration (seconds)
          <input type="number" min={MIN_SECS} max={MAX_SECS} value={duration} onChange={(e) => setDuration(e.target.value)} disabled={phase !== 'idle'} />
        </label>
      </div>
      <div className="vz-run">
        <ol className="vz-steps" aria-label="Noise profile steps">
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
            {label}
          </button>
          {phase !== 'idle' && phase !== 'done' && (
            <button type="button" className="vz-btn" onClick={reset}>
              Stop
            </button>
          )}
          <span className="vz-hint" role="status">
            {phase === 'idle' && !valid ? `Set a duration of ${MIN_SECS}–${MAX_SECS} seconds` : hint}
          </span>
        </div>
        {error && <ErrorNote error={error} />}
        {phase === 'recording' && progress && (
          <div className="vz-progress">
            <div>
              <span>Recording</span>
              <span>
                {progress.doneSec} / {progress.totalSec} s
              </span>
            </div>
            <progress max={progress.totalSec} value={progress.doneSec} aria-label="Noise recording progress" />
          </div>
        )}
        {phase === 'done' && (
          <p className="vz-note vz-note--info" role="status">
            Noise profile saved. It is applied automatically to later recordings and live measurements.
          </p>
        )}
      </div>
    </section>
  );
}
