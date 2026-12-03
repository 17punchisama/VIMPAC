import { ZONES, ZONE_ORDER, type Limits, type Zone } from './iso';
import type { LiveFrame, MotorPeak } from './types';

/** X, Y, Z = red, green, blue (each at least 3:1 against white). */
export const AXIS_COLOR = { x: '#D32F2F', y: '#2E7D32', z: '#1F5BFF' } as const;
export type AxisKey = keyof typeof AXIS_COLOR;

export function ZonePill({ zone, text }: { zone: Zone; text?: string }) {
  const z = ZONES[zone];
  return (
    <span className="vz-pill" style={{ background: z.bg, color: z.ink }}>
      {text ?? `Zone ${zone}`}
    </span>
  );
}

export function Sparkline({ values, color, max = 6 }: { values: number[]; color: string; max?: number }) {
  const n = values.length;
  const pts = values.map((v, i) => `${(4 + (i * 112) / Math.max(1, n - 1)).toFixed(1)},${(36 - (v / max) * 32).toFixed(1)}`).join(' ');
  return (
    <svg viewBox="0 0 120 40" width="120" height="40" aria-hidden="true">
      <polyline points={pts} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

const nice = (v: number) => Math.ceil(v);

/** Velocity RMS per measurement against the machine's own zone limits. */
export function TrendChart({ values, labels, limits, label }: { values: number[]; labels: string[]; limits: Limits; label: string }) {
  const top = Math.max(6, nice(limits[2] * 1.35), nice(Math.max(...values, 0) * 1.1));
  const W = 720;
  const L = 52;
  const R = 704;
  const T = 16;
  const B = 216;
  const n = values.length;
  const X = (i: number) => L + ((R - L) * i) / Math.max(1, n - 1);
  const Y = (v: number) => B - ((B - T) * v) / top;
  const bands: [Zone, number, number][] = [
    ['A', 0, limits[0]],
    ['B', limits[0], limits[1]],
    ['C', limits[1], limits[2]],
    ['D', limits[2], top],
  ];
  const tint = { A: '#EDF7F0', B: '#FFF9DC', C: '#FFF1E3', D: '#FDECEA' } as const;
  const pts = values.map((v, i) => ({ x: X(i), y: Y(v), v }));
  const last = pts[pts.length - 1];
  return (
    <svg viewBox={`0 0 ${W} 248`} width="100%" height="248" role="img" aria-label={label}>
      {bands.map(([z, a, b]) => (
        <rect key={z} x={L} y={Y(b)} width={R - L} height={Y(a) - Y(b)} fill={tint[z]} />
      ))}
      <g fontSize="11" fill="#6B7487">
        {[0, ...limits, top].map((v) => (
          <text key={v} x={L - 10} y={Y(v) + 4} textAnchor="end">
            {v}
          </text>
        ))}
        {labels.map((l, i) => (
          <text key={`${l}-${i}`} x={X(i)} y={238} textAnchor="middle">
            {l}
          </text>
        ))}
      </g>
      <g fontSize="12" fontWeight="600">
        {bands.map(([z, a, b]) => (
          <text key={z} x={R - 6} y={Y((a + b) / 2) + 4} textAnchor="end" fill={ZONES[z].ink}>
            {z}
          </text>
        ))}
      </g>
      <polyline points={pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ')} fill="none" stroke="#0F1B33" strokeWidth="2.5" strokeLinejoin="round" strokeLinecap="round" />
      {pts.map((p, i) => (
        <circle key={i} cx={p.x} cy={p.y} r={i === pts.length - 1 ? 6 : 4} fill={i === pts.length - 1 ? ZONES[bandZone(p.v, limits)].color : '#fff'} stroke="#0F1B33" strokeWidth="2" />
      ))}
      {last && (
        <text x={last.x - 10} y={last.y - 12} textAnchor="end" fontSize="13" fontWeight="600" fill="#0F1B33">
          {last.v.toFixed(1)} mm/s
        </text>
      )}
    </svg>
  );
}

function bandZone(v: number, l: Limits): Zone {
  return v < l[0] ? 'A' : v < l[1] ? 'B' : v < l[2] ? 'C' : 'D';
}

export function ZoneDonut({ counts, total }: { counts: Record<Zone, number>; total: number }) {
  let acc = 0;
  const gap = 1.6;
  const slices = ZONE_ORDER.filter((z) => counts[z] > 0).map((z) => {
    const v = (counts[z] * 100) / Math.max(1, total);
    const w = Math.max(v - gap, 0.5);
    const s = { z, dash: `${w} ${100 - w}`, offset: String(-acc) };
    acc += v;
    return s;
  });
  return (
    <svg viewBox="0 0 42 42" width="210" height="210" role="img" aria-label="Share of machines in each latest ISO zone">
      {slices.map((s) => (
        <circle key={s.z} cx="21" cy="21" r="15.9155" fill="none" stroke={ZONES[s.z].color} strokeWidth="5" strokeDasharray={s.dash} strokeDashoffset={s.offset} transform="rotate(-90 21 21)" />
      ))}
      <text x="21" y="21.5" textAnchor="middle" fontSize="7.5" fontWeight="500" fill="#0F1B33">
        {total}
      </text>
      <text x="21" y="26.5" textAnchor="middle" fontSize="2.6" fill="#6B7487">
        Machines
      </text>
    </svg>
  );
}

/** 4 coloured segments sized by the limits, with a marker at the current value. */
export function ZoneBar({ value, limits }: { value: number; limits: Limits }) {
  const top = limits[2] * 1.5;
  const pct = (v: number) => `${(Math.min(v, top) / top) * 100}%`;
  const seg = (from: number, to: number) => ({ left: pct(from), width: `${((Math.min(to, top) - from) / top) * 100}%` });
  return (
    <div className="vz-zonebar" aria-hidden="true">
      <div className="vz-zonebar__track">
        {[
          { z: 'A' as const, ...seg(0, limits[0]) },
          { z: 'B' as const, ...seg(limits[0], limits[1]) },
          { z: 'C' as const, ...seg(limits[1], limits[2]) },
          { z: 'D' as const, ...seg(limits[2], top) },
        ].map((s) => (
          <span key={s.z} style={{ left: s.left, width: s.width, background: ZONES[s.z].color }} />
        ))}
        <i style={{ left: pct(value) }} />
      </div>
      <div className="vz-zonebar__ticks">
        {limits.map((l) => (
          <span key={l} style={{ left: pct(l) }}>
            {l}
          </span>
        ))}
      </div>
    </div>
  );
}

export function WaveformChart({ frame, shown }: { frame: LiveFrame; shown: Record<AxisKey, boolean> }) {
  const W = 720;
  const H = 220;
  const L = 44;
  const t = frame.waveform.t;
  const all = (['x', 'y', 'z'] as AxisKey[]).filter((k) => shown[k]).flatMap((k) => frame.waveform[k]);
  const peak = Math.max(1, ...all.map((v) => Math.abs(v))) * 1.1;
  const t0 = t[0];
  const span = t[t.length - 1] - t0 || 1;
  const X = (tt: number) => L + ((W - L - 8) * (tt - t0)) / span;
  const Y = (v: number) => H / 2 - ((H / 2 - 10) * v) / peak;
  return (
    <svg viewBox={`0 0 ${W} ${H + 20}`} width="100%" role="img" aria-label="Vibration velocity over the last 3 seconds">
      <line x1={L} x2={W - 8} y1={H / 2} y2={H / 2} stroke="#D9DEE7" />
      <g fontSize="11" fill="#6B7487">
        <text x={L - 6} y={14} textAnchor="end">{peak.toFixed(0)}</text>
        <text x={L - 6} y={H / 2 + 4} textAnchor="end">0</text>
        <text x={L - 6} y={H - 4} textAnchor="end">-{peak.toFixed(0)}</text>
        <text x={L} y={H + 16}>-3 s</text>
        <text x={W - 8} y={H + 16} textAnchor="end">now</text>
      </g>
      {(['x', 'y', 'z'] as AxisKey[]).map(
        (k) =>
          shown[k] && (
            <polyline key={k} fill="none" stroke={AXIS_COLOR[k]} strokeWidth="1.6" strokeLinejoin="round" points={t.map((tt, i) => `${X(tt).toFixed(1)},${Y(frame.waveform[k][i]).toFixed(1)}`).join(' ')} />
          ),
      )}
    </svg>
  );
}

export function SpectrumChart({ frame, shown, peaks }: { frame: LiveFrame; shown: Record<AxisKey, boolean>; peaks: MotorPeak[] }) {
  const W = 720;
  const H = 220;
  const L = 44;
  const hz = frame.spectrum.hz;
  const maxHz = hz[hz.length - 1];
  const all = (['x', 'y', 'z'] as AxisKey[]).filter((k) => shown[k]).flatMap((k) => frame.spectrum[k]);
  const top = Math.max(1, ...all) * 1.15;
  const X = (f: number) => L + ((W - L - 8) * f) / maxHz;
  const Y = (v: number) => H - 6 - ((H - 20) * v) / top;
  return (
    <svg viewBox={`0 0 ${W} ${H + 20}`} width="100%" role="img" aria-label="Vibration frequency spectrum">
      <line x1={L} x2={W - 8} y1={H - 6} y2={H - 6} stroke="#D9DEE7" />
      <g fontSize="11" fill="#6B7487">
        {[0, 50, 100, 150, 200].map((f) => (
          <text key={f} x={X(f)} y={H + 14} textAnchor="middle">
            {f} Hz
          </text>
        ))}
        <text x={L - 6} y={Y(top) + 12} textAnchor="end">{top.toFixed(1)}</text>
        <text x={L - 6} y={H - 2} textAnchor="end">0</text>
      </g>
      {peaks.map((p) => (
        <g key={p.label}>
          <line x1={X(p.hz)} x2={X(p.hz)} y1={10} y2={H - 6} stroke="#8A93A6" strokeDasharray="4 4" />
          <text x={X(p.hz) + 4} y={20} fontSize="10" fill="#4B5468">
            {p.label}
          </text>
        </g>
      ))}
      {(['x', 'y', 'z'] as AxisKey[]).map(
        (k) =>
          shown[k] && (
            <polyline key={k} fill="none" stroke={AXIS_COLOR[k]} strokeWidth="1.6" points={hz.map((f, i) => `${X(f).toFixed(1)},${Y(frame.spectrum[k][i]).toFixed(1)}`).join(' ')} />
          ),
      )}
    </svg>
  );
}

/** Three axes against time or frequency. `signed` centres zero (waveform); otherwise zero is the baseline. */
export function SignalChart({ label, xs, series, shown, unit, signed = false, tickStep, threshold }: { label: string; xs: number[]; series: Record<AxisKey, number[]>; shown: Record<AxisKey, boolean>; unit: string; signed?: boolean; tickStep?: number; threshold?: number }) {
  const W = 720;
  const H = 220;
  const L = 48;
  const keys = (['x', 'y', 'z'] as AxisKey[]).filter((k) => shown[k]);
  const peak = keys.reduce((m, k) => series[k].reduce((a, v) => Math.max(a, Math.abs(v)), m), threshold ?? 0) * 1.1 || 1;
  // With a fixed tick step the axis starts at zero and ends on a whole step.
  const x0 = tickStep ? 0 : (xs[0] ?? 0);
  const last = xs[xs.length - 1] ?? 1;
  const span = (tickStep ? Math.ceil(last / tickStep) * tickStep : last) - x0 || 1;
  const X = (v: number) => L + ((W - L - 24) * (v - x0)) / span;
  const base = signed ? H / 2 : H - 6;
  const Y = (v: number) => base - ((base - 10) * v) / peak;
  const ticks = tickStep ? Array.from({ length: Math.round(span / tickStep) + 1 }, (_, i) => x0 + i * tickStep) : [0, 0.25, 0.5, 0.75, 1].map((f) => x0 + span * f);
  const digits = peak < 10 ? 2 : 0;
  return (
    <svg viewBox={`0 0 ${W} ${H + 20}`} width="100%" role="img" aria-label={label}>
      <line x1={L} x2={W - 16} y1={base} y2={base} stroke="#D9DEE7" />
      <g fontSize="11" fill="#6B7487">
        <text x={L - 6} y={14} textAnchor="end">{peak.toFixed(digits)}</text>
        <text x={L - 6} y={base + 4} textAnchor="end">0</text>
        {signed && (
          <text x={L - 6} y={H - 4} textAnchor="end">-{peak.toFixed(digits)}</text>
        )}
        {ticks.map((v) => (
          <text key={v} x={X(v)} y={H + 16} textAnchor="middle">
            {Number(v.toFixed(span < 10 ? 2 : 0))} {unit}
          </text>
        ))}
      </g>
      {keys.map((k) => (
        <polyline key={k} fill="none" stroke={AXIS_COLOR[k]} strokeWidth="1.2" strokeLinejoin="round" points={xs.map((v, i) => `${X(v).toFixed(1)},${Y(series[k][i]).toFixed(1)}`).join(' ')} />
      ))}
      {threshold !== undefined && (
        <g>
          <line x1={L} x2={W - 16} y1={Y(threshold)} y2={Y(threshold)} stroke="#4B5468" strokeDasharray="6 4" />
          <text x={W - 16} y={Y(threshold) - 4} textAnchor="end" fontSize="11" fill="#4B5468">
            Threshold {threshold}
          </text>
        </g>
      )}
    </svg>
  );
}
