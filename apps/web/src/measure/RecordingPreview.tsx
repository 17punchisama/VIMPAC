import { useState } from 'react';
import { useApi } from '../hooks';
import { AXIS_COLOR, SignalChart, type AxisKey } from './charts';
import { useMeasure } from './context';
import { findPeaks, MIN_PEAK_HZ } from './peaks';
import { ErrorNote } from './Shell';
import type { CollectFile, CollectPreview } from './types';

const AXES: AxisKey[] = ['x', 'y', 'z'];
const THRESHOLD_KEY = 'vimpac.fftThreshold';
const DEFAULT_THRESHOLD = '0.5';
const MAX_LISTED = 10;
/** Seconds the device drops at the start (and end) of a recording: PreprocessParams.trim_sec in the API. */
const TRIM_SEC = 0.5;

const AxisName = ({ axis }: { axis: AxisKey }) => (
  <span className="vz-axis">
    <i style={{ background: AXIS_COLOR[axis] }} aria-hidden="true" />
    Axis {axis.toUpperCase()}
  </span>
);

function Statistics({ stats }: { stats: CollectPreview['stats'] }) {
  return (
    <div className="vz-scroll">
      <table className="vz-table vz-table--compact" aria-label="Velocity statistics">
        <thead>
          <tr>
            <th scope="col">Velocity (mm/s)</th>
            <th scope="col">Min</th>
            <th scope="col">Max</th>
            <th scope="col">Average</th>
            <th scope="col">RMS</th>
          </tr>
        </thead>
        <tbody>
          {AXES.map((k) => (
            <tr key={k}>
              <th scope="row">
                <AxisName axis={k} />
              </th>
              <td>{stats[k].min.toFixed(3)}</td>
              <td>{stats[k].max.toFixed(3)}</td>
              <td>{stats[k].mean.toFixed(3)}</td>
              <td>
                <b>{stats[k].rms.toFixed(3)}</b>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function PeakSummary({ spectrum, threshold }: { spectrum: CollectPreview['spectrum']; threshold: number }) {
  return (
    <div className="vz-scroll">
      <table className="vz-table vz-table--compact" aria-label="FFT peaks">
        <thead>
          <tr>
            <th scope="col">Axis</th>
            <th scope="col">
              Peaks at or above {threshold} mm/s (strongest first, from {MIN_PEAK_HZ} Hz)
            </th>
          </tr>
        </thead>
        <tbody>
          {AXES.map((k) => {
            const peaks = findPeaks(spectrum.hz, spectrum[k], threshold);
            return (
              <tr key={k}>
                <th scope="row">
                  <AxisName axis={k} />
                </th>
                <td>
                  {peaks.length === 0 ? (
                    'No peak'
                  ) : (
                    <ul className="vz-peaks">
                      {peaks.slice(0, MAX_LISTED).map((p) => (
                        <li key={p.hz}>
                          <b>{p.hz.toFixed(1)} Hz</b> {p.amplitude.toFixed(2)} mm/s
                        </li>
                      ))}
                      {peaks.length > MAX_LISTED && <li>+{peaks.length - MAX_LISTED} more</li>}
                    </ul>
                  )}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function readThreshold(): string {
  try {
    return localStorage.getItem(THRESHOLD_KEY) ?? DEFAULT_THRESHOLD;
  } catch {
    return DEFAULT_THRESHOLD;
  }
}

/** Statistics, time-domain and FFT graphs and the peak summary of one saved recording. Give it a `key` per recording. */
export function RecordingPreview({ file }: { file: CollectFile }) {
  const measure = useMeasure();
  const preview = useApi(() => measure.collectPreview(file), [measure, file.filename, file.sampleId]);
  const [shown, setShown] = useState<Record<AxisKey, boolean>>({ x: true, y: true, z: true });
  const [text, setText] = useState(readThreshold);
  const value = Number(text);
  const threshold = text.trim() !== '' && Number.isFinite(value) && value > 0 ? value : null;
  const p = preview.data;
  // The saved signal starts counting at 0; draw it at the time it was really measured.
  const times = p?.time.t.map((t) => t + TRIM_SEC) ?? [];

  const change = (next: string) => {
    setText(next);
    if (Number(next) > 0) {
      try {
        localStorage.setItem(THRESHOLD_KEY, next); // a display preference of this browser only
      } catch {
        /* storage is unavailable: the value lasts until the page is left */
      }
    }
  };

  return (
    <section className="vz-card" aria-labelledby="vz-preview">
      <div className="vz-card__head">
        <div>
          <h2 id="vz-preview">Recent graph preview</h2>
          <p>
            {file.filename} · {file.label} · {file.machineName} · {file.durationSec} s
          </p>
        </div>
        <div className="vz-seg vz-seg--axes" role="group" aria-label="Axes shown">
          {AXES.map((k) => (
            <button type="button" key={k} aria-pressed={shown[k]} onClick={() => setShown((s) => ({ ...s, [k]: !s[k] }))}>
              <i style={{ background: AXIS_COLOR[k] }} aria-hidden="true" />
              {k.toUpperCase()}
            </button>
          ))}
        </div>
      </div>
      {preview.error && <ErrorNote error={preview.error} retry={preview.reload} />}
      {!p && !preview.error && <p role="status">Loading graphs…</p>}
      {p && (
        <>
          <h3>Statistics</h3>
          <Statistics stats={p.stats} />
          <h3>Time domain</h3>
          <p>
            Velocity (mm/s) against the time since recording started. The graph begins at {TRIM_SEC} s and stops {TRIM_SEC} s before the end: the device drops those edges to keep the values accurate.
          </p>
          {/* a tick every 5 s; long recordings use a multiple of 5 s so that the labels do not overlap */}
          <SignalChart label="Time domain graph" xs={times} series={p.time} shown={shown} unit="s" signed tickStep={5 * Math.max(1, Math.ceil((times.at(-1) ?? 0) / 60))} />
          <h3>FFT domain</h3>
          <p>Velocity amplitude (peak mm/s) by frequency, over the whole recording</p>
          <div className="vz-form">
            <label className="vz-threshold">
              FFT threshold (mm/s)
              <input type="number" min="0" step="0.1" inputMode="decimal" value={text} onChange={(e) => change(e.target.value)} />
            </label>
          </div>
          <SignalChart label="FFT domain graph" xs={p.spectrum.hz} series={p.spectrum} shown={shown} unit="Hz" tickStep={25} threshold={threshold ?? undefined} />
          <h3>Peak summary</h3>
          {threshold === null ? <p role="status">Enter a threshold above 0 to list the peaks</p> : <PeakSummary spectrum={p.spectrum} threshold={threshold} />}
        </>
      )}
    </section>
  );
}
