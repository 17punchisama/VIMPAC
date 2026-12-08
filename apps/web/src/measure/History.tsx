import { useEffect, useMemo, useState } from 'react';
import { ApiError } from '../api/client';
import { useApi } from '../hooks';
import { ZonePill } from './charts';
import { useMeasure } from './context';
import { clock, dayKey, dayLabel, download, mmss, shortDate, toCsv } from './format';
import { deltaTone, formatDelta, isoLimits, zoneOf } from './iso';
import { ErrorNote, PageHeader } from './Shell';
import type { MachineHistory, Session } from './types';

interface Row {
  s: Session;
  prev: number | null;
}

/** Sessions newest day first, newest first inside a day; `prev` is the measurement before it (any day). */
export function groupByDay(sessions: Session[]): { day: string; rows: Row[] }[] {
  const rows = sessions.map((s, i) => ({ s, prev: i > 0 ? sessions[i - 1].rms : null }));
  const days = new Map<string, Row[]>();
  for (const r of rows.reverse()) {
    const k = dayKey(r.s.at);
    days.set(k, [...(days.get(k) ?? []), r]);
  }
  return [...days.entries()].map(([day, rs]) => ({ day, rows: rs }));
}

export function History() {
  const measure = useMeasure();
  const hist = useApi(() => measure.history(), [measure]);
  const profile = useApi(() => measure.profile(), [measure]);
  const admin = profile.data?.role === 'super_admin';
  // sessions keep the username of whoever saved them; on the device the display name is the username
  const me = profile.data?.displayName ?? null;
  const [sel, setSel] = useState<string | null>(null);
  const [asking, setAsking] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const data = hist.data;
  const current = useMemo(() => data?.find((h) => h.machine.id === sel) ?? data?.[0], [data, sel]);

  // a pending question or result belongs to the machine it was asked for
  useEffect(() => {
    setAsking(null);
    setDone(null);
    setError(null);
  }, [current?.machine.id]);

  if (hist.error && !data) {
    return (
      <>
        <PageHeader title="Measurement history" subtitle="Every saved measurement, by machine and by day" />
        <ErrorNote error={hist.error} retry={hist.reload} />
      </>
    );
  }
  if (!data) return <p role="status">Loading…</p>;

  const removeDay = async (h: MachineHistory, day: string) => {
    setBusy(true);
    setError(null);
    try {
      const { deleted: n, kept } = await measure.deleteHistoryDay(h.machine.id, day);
      setDone(
        `Deleted ${n} ${n === 1 ? 'measurement' : 'measurements'} of ${dayLabel(day)}.` +
          (kept ? ` ${kept} saved by other people ${kept === 1 ? 'was' : 'were'} kept.` : ' You can measure that day again.'),
      );
      setAsking(null);
      hist.reload();
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError('network', 0, String(e)));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <PageHeader title="Measurement history" subtitle="Every saved measurement, by machine and by day. The Dashboard shows the overview and trends.">
        <a className="vz-btn vz-btn--primary" href="#/measure">
          New measurement
        </a>
      </PageHeader>
      {measure.mode === 'mock' && (
        <p className="vz-note vz-note--info" role="note">
          The data on this page is simulated to show the layout. It does not come from the sensor.
        </p>
      )}

      {data.length === 0 ? (
        <p className="vz-empty">No machine has been measured yet. Press “New measurement” to start.</p>
      ) : (
        <div className="vz-chips" role="group" aria-label="Machine">
          {data.map((h) => (
            <button type="button" key={h.machine.id} className="vz-chip" aria-pressed={h.machine.id === current?.machine.id} onClick={() => setSel(h.machine.id)}>
              {h.machine.name} · {h.machine.id} ({h.sessions.length})
            </button>
          ))}
        </div>
      )}

      {done && (
        <p className="vz-note vz-note--info" role="status">
          {done}
        </p>
      )}
      {error && <ErrorNote error={error} />}
      {current && <DayTable h={current} admin={admin} me={me} asking={asking} busy={busy} onAsk={setAsking} onDelete={(day) => void removeDay(current, day)} />}
    </>
  );
}

function DayTable({
  h,
  admin,
  me,
  asking,
  busy,
  onAsk,
  onDelete,
}: {
  h: MachineHistory;
  admin: boolean;
  me: string | null;
  asking: string | null;
  busy: boolean;
  onAsk: (day: string | null) => void;
  onDelete: (day: string) => void;
}) {
  const lim = isoLimits(h.machine.kw, h.machine.base);
  const days = groupByDay(h.sessions);
  const cols = 7;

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
          <p>
            {h.sessions.length} measurements on {days.length} {days.length === 1 ? 'day' : 'days'} · newest first
            {admin ? ' · delete a day to measure it again' : ' · you can delete measurements you saved'}
          </p>
        </div>
        <button type="button" className="vz-btn" onClick={exportCsv} disabled={h.sessions.length === 0}>
          Export CSV
        </button>
      </div>
      <div className="vz-scroll">
        <table className="vz-table">
          <thead>
            <tr>
              <th scope="col">Time</th>
              <th scope="col">Duration</th>
              <th scope="col">ISO zone</th>
              <th scope="col">mm/s RMS</th>
              <th scope="col">vs previous</th>
              <th scope="col">Prediction (1D-CNN)</th>
              <th scope="col">By</th>
            </tr>
          </thead>
          {days.map(({ day, rows }) => {
            // what the delete button removes: the whole day for a super admin, otherwise only my own
            const mine = rows.filter((r) => r.s.by === me).length;
            const n = admin ? rows.length : mine;
            const others = rows.length - n;
            const what = `${n} ${n === 1 ? 'measurement' : 'measurements'}`;
            return (
              <tbody key={day} aria-label={dayLabel(day)}>
                <tr className="vz-day">
                  <th scope="rowgroup" colSpan={cols}>
                    <div className="vz-day__head">
                      <span>
                        <b>{dayLabel(day)}</b> <small>{rows.length} {rows.length === 1 ? 'measurement' : 'measurements'}</small>
                      </span>
                      {n > 0 && asking !== day && (
                        <button type="button" className="vz-btn vz-btn--danger" disabled={busy} onClick={() => onAsk(day)}>
                          {admin ? 'Delete this day' : `Delete my measurements (${mine})`}
                        </button>
                      )}
                    </div>
                    {n > 0 && asking === day && (
                      <div className="vz-note vz-note--warn" role="alert">
                        <span>
                          Delete {admin ? `all ${what}` : `your ${what}`} of {h.machine.name} on {dayLabel(day)}? This cannot be undone.
                          {others > 0 ? ` ${others} saved by other people ${others === 1 ? 'stays' : 'stay'}.` : ''} Other days and the machine are kept.
                        </span>
                        <div className="vz-row">
                          <button type="button" className="vz-btn vz-btn--primary" disabled={busy} onClick={() => onDelete(day)}>
                            {busy ? 'Deleting…' : admin ? 'Yes, delete this day' : 'Yes, delete mine'}
                          </button>
                          <button type="button" className="vz-btn" disabled={busy} onClick={() => onAsk(null)}>
                            Cancel
                          </button>
                        </div>
                      </div>
                    )}
                  </th>
                </tr>
                {rows.map(({ s, prev }, i) => {
                  const d = prev === null ? 0 : s.rms - prev;
                  return (
                    <tr key={`${s.at}-${i}`}>
                      <td>{clock(s.at)}</td>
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
                      <td>
                        {s.by}
                        {s.by === me && <small> (you)</small>}
                      </td>
                    </tr>
                );
              })}
            </tbody>
            );
          })}
        </table>
        {h.sessions.length === 0 && <p className="vz-empty">No measurement history yet</p>}
      </div>
    </section>
  );
}
