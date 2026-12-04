import { useEffect, useMemo, useState } from 'react';
import { useApi } from '../hooks';
import { Sparkline, TrendChart, ZoneDonut, ZonePill } from './charts';
import { clock, download, mmss, shortDate, toCsv } from './format';
import { BASE_LABEL, baseMatters, deltaTone, formatDelta, isoLimits, ZONES, ZONE_ORDER, zoneOf, type Zone } from './iso';
import { useMeasure } from './context';
import { ErrorNote, PageHeader } from './Shell';
import type { MachineHistory, Session } from './types';

const TREND_WEEKS = 9;

const last = <T,>(a: T[]): T | undefined => a[a.length - 1];

function limitsOf(h: MachineHistory) {
  return isoLimits(h.machine.kw, h.machine.base);
}

function lastZone(h: MachineHistory): Zone | null {
  const s = last(h.sessions);
  return s ? zoneOf(s.rms, limitsOf(h)) : null;
}

/** Text under the trend chart: what changed, in plain words. */
export function insightFor(h: MachineHistory): { text: string; tone: 'ok' | 'warn' | 'bad' } {
  const lim = limitsOf(h);
  const s = h.sessions;
  if (s.length === 0) return { text: 'No measurements for this machine yet', tone: 'ok' };
  const z = zoneOf(s[s.length - 1].rms, lim);
  const label = s[s.length - 1].cnn?.label;
  const fault = label ? ` The model predicts ${label}.` : '';
  const rise = s.length >= 5 ? s[s.length - 1].rms - s[s.length - 5].rms : 0;
  if (z === 'D') {
    const since = s.find((x) => x.rms >= lim[2]);
    return {
      text: `In zone D since ${since ? shortDate(since.at) : '—'}, up ${rise.toFixed(1)} mm/s over the last 4 measurements.${fault} Stop and inspect as soon as possible.`,
      tone: 'bad',
    };
  }
  if (z === 'C') {
    const since = s.find((x) => x.rms >= lim[1]);
    return { text: `In zone C since ${since ? shortDate(since.at) : '—'}.${fault} Plan an inspection.`, tone: 'warn' };
  }
  return { text: `Steady in zone ${z} across the period shown. No abnormal trend.`, tone: 'ok' };
}

export function Dashboard({ focusHistory = false }: { focusHistory?: boolean }) {
  const measure = useMeasure();
  const hist = useApi(() => measure.history(), [measure]);
  const [sel, setSel] = useState<string | null>(null);
  const data = hist.data;

  useEffect(() => {
    if (focusHistory && data) document.getElementById('vz-history')?.scrollIntoView({ block: 'start' });
  }, [focusHistory, data]);

  const current = useMemo(() => data?.find((h) => h.machine.id === sel) ?? data?.[0], [data, sel]);

  if (hist.error && !data) {
    return (
      <>
        <PageHeader title="Dashboard" subtitle="Measurement history and vibration trends of the machines you track" />
        <ErrorNote error={hist.error} retry={hist.reload} />
      </>
    );
  }
  if (!data) return <p role="status">Loading…</p>;

  const zoneCounts: Record<Zone, number> = { A: 0, B: 0, C: 0, D: 0 };
  data.forEach((h) => {
    const z = lastZone(h);
    if (z) zoneCounts[z] += 1;
  });
  const measured = data.filter((h) => h.sessions.length > 0);
  const allDates = data.flatMap((h) => h.sessions.map((s) => new Date(s.at).getTime()));
  const newest = allDates.length ? Math.max(...allDates) : null;
  const monthCount = newest === null ? 0 : allDates.filter((t) => newest - t <= 30 * 86400000).length;
  const worse = data.filter((h) => h.sessions.length >= 5 && h.sessions[h.sessions.length - 1].rms - h.sessions[h.sessions.length - 5].rms >= 0.5).length;

  const kpis = [
    { label: 'Machines tracked', value: data.length, note: 'with measurement history', tone: 'muted' },
    { label: 'Measurements, last 30 days', value: monthCount, note: newest ? `Latest ${shortDate(new Date(newest).toISOString())}` : 'Never measured', tone: 'info' },
    { label: 'Latest in zone C or D', value: zoneCounts.C + zoneCounts.D, note: `${zoneCounts.D} in zone D`, tone: 'bad' },
    { label: 'Getting worse', value: worse, note: 'up ≥ 0.5 mm/s over 4 measurements', tone: 'warn' },
  ];

  return (
    <>
      <PageHeader title="Dashboard" subtitle="Measurement history and vibration trends of the machines you track">
        <a className="vz-btn vz-btn--primary" href="#/measure">
          New measurement
        </a>
      </PageHeader>

      {measure.mode === 'mock' && (
        <p className="vz-note vz-note--info" role="note">
          The data on this page is simulated to show the layout. It does not come from the sensor.
        </p>
      )}

      <section className="vz-grid vz-grid--kpi" aria-label="Summary">
        {kpis.map((k) => (
          <div className="vz-card vz-kpi" key={k.label}>
            <span>{k.label}</span>
            <div>
              <strong>{k.value}</strong>
              <small className={`vz-tone vz-tone--${k.tone}`}>{k.note}</small>
            </div>
          </div>
        ))}
      </section>

      {data.length === 0 ? (
        <p className="vz-empty">No machine has been measured yet. Press “New measurement” to start.</p>
      ) : (
        <section className="vz-grid vz-grid--cards" aria-label="Machines">
          {data.map((h) => {
            const s = h.sessions;
            const lastS = last(s);
            const z = lastZone(h);
            const prev = s.length > 1 ? s[s.length - 2].rms : null;
            const d = lastS && prev !== null ? lastS.rms - prev : 0;
            const on = h.machine.id === current?.machine.id;
            return (
              <button type="button" key={h.machine.id} className={`vz-machine${on ? ' is-on' : ''}`} aria-pressed={on} onClick={() => setSel(h.machine.id)}>
                <span className="vz-machine__top">
                  <span>
                    <strong>{h.machine.name}</strong>
                    <small>
                      {h.machine.id} · {h.machine.kw} kW{baseMatters(h.machine.kw) && ` · ${BASE_LABEL[h.machine.base]}`}
                    </small>
                  </span>
                  {z && <ZonePill zone={z} />}
                </span>
                <span className="vz-machine__mid">
                  <span>
                    <b>{lastS ? lastS.rms.toFixed(1) : '—'}</b> <small>mm/s</small>
                    {prev !== null && <em className={`vz-delta vz-delta--${deltaTone(d)}`}>{formatDelta(d)} vs previous</em>}
                  </span>
                  {s.length > 1 && z && <Sparkline values={s.slice(-TREND_WEEKS).map((x) => x.rms)} color={ZONES[z].color} />}
                </span>
                <small className="vz-machine__foot">
                  {lastS ? `Last measured ${shortDate(lastS.at)} · ${s.length} measurements${lastS.cnn ? ` · ${lastS.cnn.label}` : ''}` : 'Not measured yet'}
                </small>
              </button>
            );
          })}
        </section>
      )}

      {current && (
        <section className="vz-split">
          <div className="vz-card vz-grow">
            <div className="vz-card__head">
              <div>
                <h2>Vibration trend · {current.machine.name}</h2>
                <p>mm/s RMS of each measurement against the ISO zones for this machine class · select a card above to switch machine</p>
              </div>
              <span className="vz-tag">Last {Math.min(TREND_WEEKS, current.sessions.length)}</span>
            </div>
            {current.sessions.length > 0 ? (
              <>
                <TrendChart
                  values={current.sessions.slice(-TREND_WEEKS).map((s) => s.rms)}
                  labels={current.sessions.slice(-TREND_WEEKS).map((s) => shortDate(s.at))}
                  limits={limitsOf(current)}
                  label={`Vibration trend in mm/s RMS of ${current.machine.name} against ISO zones A to D`}
                />
                {(() => {
                  const i = insightFor(current);
                  return (
                    <p className={`vz-insight vz-insight--${i.tone}`}>
                      <strong>{i.tone === 'ok' ? 'Normal' : i.tone === 'warn' ? 'Caution' : 'Danger'}</strong> {i.text}
                    </p>
                  );
                })()}
              </>
            ) : (
              <p className="vz-empty">No measurements for this machine yet</p>
            )}
          </div>

          <div className="vz-card vz-side-card">
            <div>
              <h2>Latest zone per machine</h2>
              <p>From the most recent measurement</p>
            </div>
            <div className="vz-donut">
              <ZoneDonut counts={zoneCounts} total={measured.length} />
            </div>
            <ul className="vz-legend">
              {ZONE_ORDER.map((z) => (
                <li key={z}>
                  <span className="vz-swatch" style={{ background: ZONES[z].color }} aria-hidden="true" />
                  <b>Zone {z}</b>
                  <span>{ZONES[z].text}</span>
                  <b>{zoneCounts[z]}</b>
                </li>
              ))}
            </ul>
          </div>
        </section>
      )}

      {current && <HistoryTable h={current} />}
    </>
  );
}

function HistoryTable({ h }: { h: MachineHistory }) {
  const lim = limitsOf(h);
  const rows = [...h.sessions].map((s, i, a) => ({ s, i, prev: i > 0 ? a[i - 1].rms : null })).reverse();

  const exportCsv = () =>
    download(
      `${h.machine.id}-history.csv`,
      toCsv(
        ['date', 'time', 'duration_s', 'zone', 'rms_mms', 'delta_mms', 'prediction', 'confidence_pct', 'by'],
        h.sessions.map((s, i, a) => [
          shortDate(s.at),
          clock(s.at),
          s.durationSec,
          zoneOf(s.rms, lim),
          s.rms.toFixed(2),
          i > 0 ? (s.rms - a[i - 1].rms).toFixed(2) : '',
          s.cnn?.label ?? '',
          s.cnn ? Math.round(s.cnn.confidence * 100) : '',
          s.by,
        ]),
      ),
    );

  return (
    <section className="vz-card vz-table-card" id="vz-history" aria-labelledby="vz-history-title">
      <div className="vz-card__head">
        <div>
          <h2 id="vz-history-title">Measurement history · {h.machine.name}</h2>
          <p>{h.sessions.length} measurements · newest first</p>
        </div>
        <button type="button" className="vz-btn" onClick={exportCsv} disabled={h.sessions.length === 0}>
          Export CSV
        </button>
      </div>
      <div className="vz-scroll">
        <table className="vz-table">
          <thead>
            <tr>
              <th scope="col">Date</th>
              <th scope="col">Duration</th>
              <th scope="col">ISO zone</th>
              <th scope="col">mm/s RMS</th>
              <th scope="col">vs previous</th>
              <th scope="col">Prediction (1D-CNN)</th>
              <th scope="col">By</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ s, i, prev }: { s: Session; i: number; prev: number | null }) => {
              const d = prev === null ? 0 : s.rms - prev;
              return (
                <tr key={`${s.at}-${i}`}>
                  <td>
                    {shortDate(s.at)} <small>{clock(s.at)}</small>
                  </td>
                  <td>{mmss(s.durationSec)}</td>
                  <td>
                    <ZonePill zone={zoneOf(s.rms, lim)} />
                  </td>
                  <td>
                    <b>{s.rms.toFixed(2)}</b>
                  </td>
                  <td className={`vz-delta vz-delta--${deltaTone(d)}`}>{prev === null ? '—' : formatDelta(d)}</td>
                  <td>
                    {s.cnn ? (
                      <>
                        {s.cnn.label} <small>{Math.round(s.cnn.confidence * 100)}%</small>
                      </>
                    ) : (
                      '—'
                    )}
                  </td>
                  <td>{s.by}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        {h.sessions.length === 0 && <p className="vz-empty">No measurement history yet</p>}
      </div>
    </section>
  );
}
