import { useEffect, useRef, useState } from 'react';
import { ApiError } from '../api/client';
import { useApi } from '../hooks';
import { AXIS_COLOR, type AxisKey } from './charts';
import { useMeasure } from './context';
import { mmss } from './format';
import { ErrorNote, PageHeader } from './Shell';
import type { AxisMotion, LiveFrame, LiveHandle, LiveMotion, MachineSetup } from './types';

const AXES: AxisKey[] = ['x', 'y', 'z'];
const NAME: Record<AxisKey, string> = { x: 'X', y: 'Y', z: 'Z' };

/** Live session for this screen only: no machine, no motor lines, just the sensor. */
const PROBE: MachineSetup = { name: '6-axis motion', id: 'motion', kw: 1, base: 'rigid', rpm: null, supplyHz: null, customLimit: null };

/** Three significant digits, so 0.0123° and 154 µm both read well. */
export const sig = (v: number) => (v === 0 ? '0' : Math.abs(v) >= 100 ? v.toFixed(0) : v.toPrecision(3));

/** Axis with the largest peak-to-peak value. */
export function dominant(m: Record<AxisKey, AxisMotion>): AxisKey {
  return AXES.reduce((a, b) => (m[a].pp >= m[b].pp ? a : b));
}

// ---------- isometric figure ----------
// Z up, X to the lower left, Y to the lower right (right-handed, seen from above and in front).
const W = 360;
const H = 320;
const C = { x: W / 2, y: H / 2 + 10 };
const DIR: Record<AxisKey, [number, number]> = { x: [-0.866, 0.5], y: [0.866, 0.5], z: [0, -1] };
const MIN_LEN = 14;
const MAX_LEN = 118;
/** For the rotation about an axis: the two other axes, in right-hand order (rotation goes u -> v). */
const PLANE: Record<AxisKey, [AxisKey, AxisKey]> = { x: ['y', 'z'], y: ['z', 'x'], z: ['x', 'y'] };

const pt = (k: AxisKey, len: number, sign = 1): [number, number] => [C.x + DIR[k][0] * len * sign, C.y + DIR[k][1] * len * sign];
const scaled = (v: number, max: number) => (max > 0 ? MIN_LEN + (MAX_LEN - MIN_LEN) * Math.min(1, v / max) : MIN_LEN);

function Markers({ id }: { id: string }) {
  return (
    <defs>
      {AXES.map((k) => (
        <marker key={k} id={`${id}-${k}`} viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
          <path d="M0 0L10 5L0 10z" fill={AXIS_COLOR[k]} />
        </marker>
      ))}
    </defs>
  );
}

/** Faint full-length axes and the sensor block, shared by both figures. */
function Frame() {
  return (
    <g aria-hidden="true">
      {AXES.map((k) => {
        const [x1, y1] = pt(k, MAX_LEN + 12, -1);
        const [x2, y2] = pt(k, MAX_LEN + 12);
        return <line key={k} x1={x1} y1={y1} x2={x2} y2={y2} stroke="#c9cfdb" strokeDasharray="3 4" />;
      })}
      <polygon
        points={[
          [C.x, C.y - 12],
          [C.x + 14, C.y - 4],
          [C.x + 14, C.y + 12],
          [C.x, C.y + 20],
          [C.x - 14, C.y + 12],
          [C.x - 14, C.y - 4],
        ]
          .map((p) => p.join(','))
          .join(' ')}
        fill="#eef1f6"
        stroke="#8a94a8"
      />
      <path d={`M${C.x - 14} ${C.y - 4}L${C.x} ${C.y + 4}L${C.x + 14} ${C.y - 4}M${C.x} ${C.y + 4}V${C.y + 20}`} fill="none" stroke="#8a94a8" />
    </g>
  );
}

function Label({ x, y, text, k }: { x: number; y: number; text: string; k: AxisKey }) {
  const anchor = x < C.x - 4 ? 'end' : x > C.x + 4 ? 'start' : 'middle';
  return (
    <text x={x} y={y} textAnchor={anchor} dominantBaseline="middle" fontSize="12" fontWeight="600" fill={AXIS_COLOR[k]} paintOrder="stroke" stroke="#fff" strokeWidth="3">
      {text}
    </text>
  );
}

/** Six straight arrows (±X, ±Y, ±Z), each as long as the largest excursion that way. */
export function LinearFigure({ m }: { m: LiveMotion['linear'] }) {
  const max = Math.max(...AXES.flatMap((k) => [m[k].pos, m[k].neg]));
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="vz-motion__fig" role="img" aria-label={`Linear displacement: ${AXES.map((k) => `${NAME[k]} ${sig(m[k].pp)} micrometres peak to peak`).join(', ')}`}>
      <Markers id="lin" />
      <Frame />
      {AXES.flatMap((k) =>
        ([1, -1] as const).map((sign) => {
          const v = sign === 1 ? m[k].pos : m[k].neg;
          const len = scaled(v, max);
          const [x0, y0] = pt(k, 16, sign);
          const [x1, y1] = pt(k, 16 + len, sign);
          const [lx, ly] = pt(k, 16 + len + 16, sign);
          return (
            <g key={`${k}${sign}`}>
              <line x1={x0} y1={y0} x2={x1} y2={y1} stroke={AXIS_COLOR[k]} strokeWidth={sign === 1 ? 4 : 3} strokeDasharray={sign === 1 ? undefined : '7 3'} markerEnd={`url(#lin-${k})`} />
              <Label x={lx} y={ly} k={k} text={`${sign === 1 ? '+' : '−'}${NAME[k]} ${sig(v)}`} />
            </g>
          );
        }),
      )}
    </svg>
  );
}

/** A double-headed arc around each axis; the longer the arc, the larger the rotation (peak-to-peak). */
export function AngularFigure({ m }: { m: LiveMotion['angular'] }) {
  const max = Math.max(...AXES.map((k) => m[k].pp));
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="vz-motion__fig" role="img" aria-label={`Rotation: ${AXES.map((k) => `about ${NAME[k]} ${sig(m[k].pp)} degrees peak to peak`).join(', ')}`}>
      <Markers id="ang" />
      <Frame />
      {AXES.map((k) => {
        const [u, v] = PLANE[k];
        const share = max > 0 ? Math.min(1, m[k].pp / max) : 0;
        const sweep = (40 + 260 * share) * (Math.PI / 180);
        const r = 30;
        const [cx, cy] = pt(k, 84);
        const pts: string[] = [];
        for (let i = 0; i <= 32; i++) {
          const t = -sweep / 2 + (sweep * i) / 32;
          const px = cx + r * (DIR[u][0] * Math.cos(t) + DIR[v][0] * Math.sin(t));
          const py = cy + r * (DIR[u][1] * Math.cos(t) + DIR[v][1] * Math.sin(t));
          pts.push(`${px.toFixed(1)},${py.toFixed(1)}`);
        }
        const [ax, ay] = pt(k, 84 + r + 8);
        const [lx, ly] = pt(k, MAX_LEN + 24);
        return (
          <g key={k}>
            <line x1={C.x} y1={C.y} x2={ax} y2={ay} stroke={AXIS_COLOR[k]} strokeWidth="2" />
            <polyline points={pts.join(' ')} fill="none" stroke={AXIS_COLOR[k]} strokeWidth={2 + 3 * share} markerStart={`url(#ang-${k})`} markerEnd={`url(#ang-${k})`} />
            <Label x={lx} y={ly} k={k} text={`${NAME[k]} ${sig(m[k].pp)}°`} />
          </g>
        );
      })}
    </svg>
  );
}

function AxisTable({ m, kind }: { m: LiveMotion['linear']; kind: 'linear' | 'angular' }) {
  const unit = kind === 'linear' ? 'µm' : '°';
  return (
    <table className="vz-table vz-table--compact">
      <thead>
        <tr>
          <th scope="col">{kind === 'linear' ? 'Along' : 'About'}</th>
          <th scope="col">+ ({unit})</th>
          <th scope="col">− ({unit})</th>
          <th scope="col">p-p ({unit})</th>
          <th scope="col">RMS ({kind === 'linear' ? 'mm/s' : '°/s'})</th>
        </tr>
      </thead>
      <tbody>
        {AXES.map((k) => (
          <tr key={k}>
            <th scope="row">
              <i className="vz-swatch" style={{ background: AXIS_COLOR[k] }} aria-hidden="true" /> {NAME[k]}
            </th>
            <td>{sig(m[k].pos)}</td>
            <td>{sig(m[k].neg)}</td>
            <td>
              <b>{sig(m[k].pp)}</b>
            </td>
            <td>{sig(m[k].rms)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function Motion() {
  const measure = useMeasure();
  const profile = useApi(() => measure.profile(), [measure]);
  const [running, setRunning] = useState(false);
  const [frame, setFrame] = useState<LiveFrame | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const handle = useRef<LiveHandle | null>(null);

  useEffect(() => {
    if (!running) return;
    setFrame(null);
    setError(null);
    try {
      handle.current = measure.startLive(PROBE, setFrame, (e) => {
        setError(e);
        setRunning(false);
      }, { gyro: true });
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError('network', 0, String(e)));
      setRunning(false);
    }
    return () => {
      handle.current?.cancel();
      handle.current = null;
    };
  }, [measure, running]);

  const m = frame?.motion ?? null;

  if (profile.data && profile.data.role !== 'super_admin') {
    return (
      <>
        <PageHeader title="6-axis motion" subtitle="Which way the machine shakes, in 6 axes" />
        <p className="vz-note vz-note--bad" role="alert">
          This page is for Super admins only
        </p>
      </>
    );
  }

  return (
    <>
      <PageHeader title="6-axis motion" subtitle="Which way the machine shakes: 3 linear axes from the accelerometer and 3 rotations from the gyroscope.">
        {frame && running && (
          <span className="vz-live">
            <i className="vz-dot vz-dot--live" aria-hidden="true" /> Measuring live · {mmss(frame.elapsedSec)}
          </span>
        )}
        <span className="vz-tag vz-tag--gold">Super admin only</span>
        <button type="button" className={`vz-btn ${running ? '' : 'vz-btn--primary'}`} onClick={() => setRunning((r) => !r)} disabled={!profile.data}>
          {running ? 'Stop' : 'Start measuring'}
        </button>
      </PageHeader>
      {measure.mode === 'mock' && (
        <p className="vz-note vz-note--info" role="note">
          Demo mode: the motion is simulated. Nothing is read from the sensor.
        </p>
      )}
      {error && <ErrorNote error={error} />}

      {!running && !frame && !error && (
        <section className="vz-card">
          <h2>How to read it</h2>
          <p>
            Start measuring with the sensor mounted on the machine. Hold it still for the first 3 seconds so it can level against gravity: Z then points up, X and Y lie flat as the sensor is
            mounted. Starting here stops any other live measurement, because there is one sensor.
          </p>
          <p>Arrows grow with the largest movement that way over the last 3 seconds (10–200 Hz). The solid arrow is the + side, the dashed one the − side.</p>
        </section>
      )}
      {running && !frame && !error && <p role="status">Levelling the sensor against gravity. Hold it still…</p>}
      {frame && !m && (
        <p className="vz-note vz-note--bad" role="alert">
          The device did not send gyroscope data. Update the device software.
        </p>
      )}

      {frame && m && (
        <>
          <section className="vz-card" aria-label="Summary">
            <p className="vz-motion__summary">
              Moves most <b>along {NAME[dominant(m.linear)]}</b> ({sig(m.linear[dominant(m.linear)].pp)} µm p-p) and rocks most <b>about {NAME[dominant(m.angular)]}</b> (
              {sig(m.angular[dominant(m.angular)].pp)}° p-p).
            </p>
            <p className={`vz-hint ${m.rateHz < 900 || m.gyroClipping ? 'vz-tone--warn' : ''}`}>
              Sample rate {m.rateHz.toFixed(0)} Hz with the gyroscope
              {m.rateHz < 900 ? ' · below 1 kHz, so high frequencies are less reliable' : ''}
              {m.gyroClipping ? ' · gyroscope at its ±250 °/s limit' : ''}
              {frame.clipping ? ' · accelerometer clipping at ±2 g' : ''}
            </p>
          </section>
          <section className="vz-split">
            <div className="vz-card">
              <div className="vz-card__head">
                <div>
                  <h2>Linear vibration (displacement)</h2>
                  <p>Accelerometer · µm each way along X, Y and Z</p>
                </div>
              </div>
              <LinearFigure m={m.linear} />
              <AxisTable m={m.linear} kind="linear" />
            </div>
            <div className="vz-card">
              <div className="vz-card__head">
                <div>
                  <h2>Rotation (angular displacement)</h2>
                  <p>Gyroscope · degrees of rocking about X, Y and Z</p>
                </div>
              </div>
              <AngularFigure m={m.angular} />
              <AxisTable m={m.angular} kind="angular" />
            </div>
          </section>
          <p className="vz-hint">Arrow lengths are scaled to the largest value in each picture, so compare the numbers between the two pictures, not the lengths. Below 10 Hz is not included.</p>
        </>
      )}
    </>
  );
}
