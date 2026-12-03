import { useState } from 'react';
import { useApi } from '../hooks';
import { AXIS_COLOR, SignalChart, type AxisKey } from './charts';
import { useMeasure } from './context';
import { ErrorNote } from './Shell';
import type { CollectFile } from './types';

const AXES: AxisKey[] = ['x', 'y', 'z'];

/** Time-domain and FFT graphs of one saved recording. Give it a `key` per recording. */
export function RecordingPreview({ file }: { file: CollectFile }) {
  const measure = useMeasure();
  const preview = useApi(() => measure.collectPreview(file), [measure, file.filename, file.sampleId]);
  const [shown, setShown] = useState<Record<AxisKey, boolean>>({ x: true, y: true, z: true });
  const p = preview.data;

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
          <h3>Time domain</h3>
          <p>Velocity (mm/s) in the first second of the recording</p>
          <SignalChart label="Time domain graph" xs={p.time.t} series={p.time} shown={shown} unit="s" signed />
          <h3>FFT domain</h3>
          <p>Velocity amplitude (peak mm/s) by frequency, over the whole recording</p>
          <SignalChart label="FFT domain graph" xs={p.spectrum.hz} series={p.spectrum} shown={shown} unit="Hz" />
        </>
      )}
    </section>
  );
}
