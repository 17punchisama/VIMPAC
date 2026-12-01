import { useEffect, useMemo, useState } from 'react';
import { useApi } from '../hooks';
import { Sparkline, TrendChart, ZoneDonut, ZonePill } from './charts';
import { clock, download, mmss, thaiDate, toCsv } from './format';
import { BASE_LABEL, deltaTone, formatDelta, isoLimits, ZONES, ZONE_ORDER, zoneOf, type Zone } from './iso';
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
  if (s.length === 0) return { text: 'ยังไม่มีการวัดของเครื่องนี้', tone: 'ok' };
  const z = zoneOf(s[s.length - 1].rms, lim);
  const label = s[s.length - 1].cnn?.label;
  const fault = label ? ` ผลทำนายเป็น ${label}` : '';
  const rise = s.length >= 5 ? s[s.length - 1].rms - s[s.length - 5].rms : 0;
  if (z === 'D') {
    const since = s.find((x) => x.rms >= lim[2]);
    return {
      text: `อยู่โซน D ตั้งแต่ ${since ? thaiDate(since.at) : '—'} และเพิ่มขึ้น ${rise.toFixed(1)} mm/s ใน 4 ครั้งล่าสุด${fault} ควรหยุดตรวจสอบโดยเร็ว`,
      tone: 'bad',
    };
  }
  if (z === 'C') {
    const since = s.find((x) => x.rms >= lim[1]);
    return { text: `เข้าโซน C ตั้งแต่ ${since ? thaiDate(since.at) : '—'}${fault} ควรวางแผนตรวจซ่อม`, tone: 'warn' };
  }
  return { text: `ค่าคงที่อยู่ในโซน ${z} ตลอดช่วงที่แสดง ไม่พบแนวโน้มผิดปกติ`, tone: 'ok' };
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
        <PageHeader title="แดชบอร์ด" subtitle="ประวัติการวัดและแนวโน้มการสั่นของเครื่องจักรที่ติดตาม" />
        <ErrorNote error={hist.error} retry={hist.reload} />
      </>
    );
  }
  if (!data) return <p role="status">กำลังโหลด…</p>;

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
    { label: 'เครื่องจักรที่ติดตาม', value: data.length, note: 'มีประวัติการวัด', tone: 'muted' },
    { label: 'การวัดใน 30 วันล่าสุด', value: monthCount, note: newest ? `วัดล่าสุด ${thaiDate(new Date(newest).toISOString())}` : 'ยังไม่เคยวัด', tone: 'info' },
    { label: 'ล่าสุดอยู่โซน C หรือ D', value: zoneCounts.C + zoneCounts.D, note: `${zoneCounts.D} เครื่องโซน D`, tone: 'bad' },
    { label: 'แนวโน้มแย่ลง', value: worse, note: 'เพิ่ม ≥ 0.5 mm/s ใน 4 ครั้ง', tone: 'warn' },
  ];

  return (
    <>
      <PageHeader title="แดชบอร์ด" subtitle="ประวัติการวัดและแนวโน้มการสั่นของเครื่องจักรที่ติดตาม">
        <a className="vz-btn vz-btn--primary" href="#/measure">
          เริ่มวัดใหม่
        </a>
      </PageHeader>

      {measure.mode === 'mock' && (
        <p className="vz-note vz-note--info" role="note">
          ข้อมูลในหน้านี้เป็นข้อมูลจำลองสำหรับดูหน้าตา ไม่ได้มาจากเซนเซอร์
        </p>
      )}

      <section className="vz-grid vz-grid--kpi" aria-label="สรุป">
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
        <p className="vz-empty">ยังไม่มีเครื่องจักรที่เคยวัด กด “เริ่มวัดใหม่” เพื่อเริ่มต้น</p>
      ) : (
        <section className="vz-grid vz-grid--cards" aria-label="เครื่องจักร">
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
                      {h.machine.id} · {h.machine.kw} kW · {BASE_LABEL[h.machine.base]}
                    </small>
                  </span>
                  {z && <ZonePill zone={z} />}
                </span>
                <span className="vz-machine__mid">
                  <span>
                    <b>{lastS ? lastS.rms.toFixed(1) : '—'}</b> <small>mm/s</small>
                    {prev !== null && <em className={`vz-delta vz-delta--${deltaTone(d)}`}>{formatDelta(d)} จากครั้งก่อน</em>}
                  </span>
                  {s.length > 1 && z && <Sparkline values={s.slice(-TREND_WEEKS).map((x) => x.rms)} color={ZONES[z].color} />}
                </span>
                <small className="vz-machine__foot">
                  {lastS ? `วัดล่าสุด ${thaiDate(lastS.at)} · ${s.length} ครั้ง${lastS.cnn ? ` · ${lastS.cnn.label}` : ''}` : 'ยังไม่มีการวัด'}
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
                <h2>แนวโน้มการสั่น · {current.machine.name}</h2>
                <p>mm/s RMS ของแต่ละครั้งที่วัด เทียบโซน ISO ของเครื่องกลุ่มนี้ · กดการ์ดด้านบนเพื่อเปลี่ยนเครื่อง</p>
              </div>
              <span className="vz-tag">{Math.min(TREND_WEEKS, current.sessions.length)} ครั้งล่าสุด</span>
            </div>
            {current.sessions.length > 0 ? (
              <>
                <TrendChart
                  values={current.sessions.slice(-TREND_WEEKS).map((s) => s.rms)}
                  labels={current.sessions.slice(-TREND_WEEKS).map((s) => thaiDate(s.at))}
                  limits={limitsOf(current)}
                  label={`แนวโน้มค่าการสั่น mm/s RMS ของ ${current.machine.name} เทียบกับโซน ISO A ถึง D`}
                />
                {(() => {
                  const i = insightFor(current);
                  return (
                    <p className={`vz-insight vz-insight--${i.tone}`}>
                      <strong>{i.tone === 'ok' ? 'ปกติ' : i.tone === 'warn' ? 'ควรระวัง' : 'อันตราย'}</strong> {i.text}
                    </p>
                  );
                })()}
              </>
            ) : (
              <p className="vz-empty">ยังไม่มีการวัดของเครื่องนี้</p>
            )}
          </div>

          <div className="vz-card vz-side-card">
            <div>
              <h2>โซนล่าสุดของแต่ละเครื่อง</h2>
              <p>จากการวัดครั้งล่าสุด</p>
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
          thaiDate(s.at),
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
          <h2 id="vz-history-title">ประวัติการวัด · {h.machine.name}</h2>
          <p>{h.sessions.length} ครั้ง · ล่าสุดอยู่บนสุด</p>
        </div>
        <button type="button" className="vz-btn" onClick={exportCsv} disabled={h.sessions.length === 0}>
          ส่งออก CSV
        </button>
      </div>
      <div className="vz-scroll">
        <table className="vz-table">
          <thead>
            <tr>
              <th scope="col">วันที่วัด</th>
              <th scope="col">ระยะเวลา</th>
              <th scope="col">โซน ISO</th>
              <th scope="col">mm/s RMS</th>
              <th scope="col">เทียบครั้งก่อน</th>
              <th scope="col">ผลทำนาย (1D-CNN)</th>
              <th scope="col">ผู้วัด</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(({ s, i, prev }: { s: Session; i: number; prev: number | null }) => {
              const d = prev === null ? 0 : s.rms - prev;
              return (
                <tr key={`${s.at}-${i}`}>
                  <td>
                    {thaiDate(s.at)} <small>{clock(s.at)}</small>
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
        {h.sessions.length === 0 && <p className="vz-empty">ยังไม่มีประวัติการวัด</p>}
      </div>
    </section>
  );
}
