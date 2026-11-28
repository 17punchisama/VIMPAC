export interface Series {
  id: string;
  label: string;
  values: number[];
  /** SVG stroke-dasharray; lines are told apart by pattern, not only by colour. */
  dash?: string;
}

export const AXIS_DASH: Record<string, string> = { x: '', y: '9 4', z: '2 3' };

interface Props {
  series: Series[];
  xMin: number;
  xMax: number;
  yMin?: number;
  yMax?: number;
  xLabel: string;
  yLabel: string;
  /** Custom x tick labels at fractions 0..1 of the x range. */
  xTicks?: { at: number; label: string }[];
  threshold?: { value: number; label: string };
  ariaLabel: string;
  height?: number;
}

const W = 640;
const M = { l: 52, r: 14, t: 12, b: 38 };

function niceRange(lo: number, hi: number): [number, number] {
  if (!Number.isFinite(lo) || !Number.isFinite(hi) || lo === hi) return [lo - 1, hi + 1];
  const pad = (hi - lo) * 0.08;
  return [lo - pad, hi + pad];
}

export function LineChart({ series, xMin, xMax, yMin, yMax, xLabel, yLabel, xTicks, threshold, ariaLabel, height = 220 }: Props) {
  const all = series.flatMap((s) => s.values);
  if (threshold) all.push(threshold.value);
  const [autoLo, autoHi] = niceRange(Math.min(...all, 0), Math.max(...all, 0.001));
  const lo = yMin ?? autoLo;
  const hi = yMax ?? autoHi;
  const pw = W - M.l - M.r;
  const ph = height - M.t - M.b;
  const px = (f: number) => M.l + f * pw;
  const py = (v: number) => M.t + (1 - (v - lo) / (hi - lo)) * ph;
  const ticks = xTicks ?? [0, 0.25, 0.5, 0.75, 1].map((f) => ({ at: f, label: String(Math.round(xMin + f * (xMax - xMin))) }));
  const yTicks = [0, 0.25, 0.5, 0.75, 1].map((f) => lo + f * (hi - lo));

  return (
    <figure className="chart">
      {/* narrow screens scroll the plot sideways instead of shrinking the text */}
      <div className="chart__scroll" tabIndex={0} aria-label={`${ariaLabel} (เลื่อนดูได้)`} role="group">
      <svg viewBox={`0 0 ${W} ${height}`} role="img" aria-label={ariaLabel} preserveAspectRatio="xMidYMid meet">
        <rect x={M.l} y={M.t} width={pw} height={ph} className="chart__plot" />
        {yTicks.map((t) => (
          <g key={t}>
            <line x1={M.l} x2={M.l + pw} y1={py(t)} y2={py(t)} className="chart__grid" />
            <text x={M.l - 6} y={py(t) + 4} textAnchor="end" className="chart__tick">
              {Math.abs(t) >= 100 ? t.toFixed(0) : t.toFixed(2)}
            </text>
          </g>
        ))}
        {ticks.map((t) => (
          <text key={t.at} x={px(t.at)} y={height - M.b + 16} textAnchor={t.at <= 0 ? 'start' : t.at >= 1 ? 'end' : 'middle'} className="chart__tick">
            {t.label}
          </text>
        ))}
        <text x={M.l + pw / 2} y={height - 4} textAnchor="middle" className="chart__axis">
          {xLabel}
        </text>
        <text transform={`translate(12 ${M.t + ph / 2}) rotate(-90)`} textAnchor="middle" className="chart__axis">
          {yLabel}
        </text>
        {threshold && (
          <g>
            <line x1={M.l} x2={M.l + pw} y1={py(threshold.value)} y2={py(threshold.value)} className="chart__threshold" />
            <text x={M.l + pw - 4} y={py(threshold.value) - 5} textAnchor="end" className="chart__threshold-label">
              {threshold.label}
            </text>
          </g>
        )}
        {series.map((s) => {
          const n = s.values.length;
          const pts = s.values.map((v, i) => `${px(n > 1 ? i / (n - 1) : 0).toFixed(1)},${py(v).toFixed(1)}`).join(' ');
          return (
            <polyline key={s.id} points={pts} fill="none" className="chart__line" strokeDasharray={s.dash || undefined} data-series={s.id} />
          );
        })}
      </svg>
      </div>
      <figcaption className="chart__legend">
        {series.map((s) => (
          <span key={s.id} className="chart__legend-item">
            <svg width="34" height="10" aria-hidden="true">
              <line x1="0" x2="34" y1="5" y2="5" className="chart__line" strokeDasharray={s.dash || undefined} />
            </svg>
            {s.label}
          </span>
        ))}
        {threshold && (
          <span className="chart__legend-item">
            <svg width="34" height="10" aria-hidden="true">
              <line x1="0" x2="34" y1="5" y2="5" className="chart__threshold" />
            </svg>
            {threshold.label}
          </span>
        )}
      </figcaption>
    </figure>
  );
}
