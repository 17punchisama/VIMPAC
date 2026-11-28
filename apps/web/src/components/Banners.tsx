import { useState } from 'react';
import { formatDateTime } from '../lib/format';

interface Props {
  offline: boolean;
  lastOkAt: number | null;
  /** undefined = not known yet (no status received) */
  timeSynced: boolean | undefined;
}

/** Banners shown on every page when their condition holds (wireframe: "แบนเนอร์"). */
export function Banners({ offline, lastOkAt, timeSynced }: Props) {
  const [dismissed, setDismissed] = useState(false);
  return (
    <div className="banners">
      {offline && (
        <div className="banner banner--offline" role="alert">
          <strong>ออฟไลน์</strong>
          <span>
            ติดต่ออุปกรณ์ไม่ได้ ·{' '}
            {lastOkAt ? `แสดงข้อมูลล่าสุดที่ได้รับเมื่อ ${formatDateTime(lastOkAt)}` : 'ยังไม่เคยได้รับข้อมูลจากอุปกรณ์'}
          </span>
        </div>
      )}
      {timeSynced === false && !dismissed && (
        <div className="banner banner--time" role="status">
          <strong>เวลายังไม่ sync</strong>
          <span>เวลาของอุปกรณ์ยังไม่ sync ข้อมูลช่วงนี้อาจมีเวลาคลาดเคลื่อน</span>
          <button type="button" className="btn btn--ghost" onClick={() => setDismissed(true)}>
            ปิด
          </button>
        </div>
      )}
    </div>
  );
}
