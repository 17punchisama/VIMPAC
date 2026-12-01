const MONTHS = ['ม.ค.', 'ก.พ.', 'มี.ค.', 'เม.ย.', 'พ.ค.', 'มิ.ย.', 'ก.ค.', 'ส.ค.', 'ก.ย.', 'ต.ค.', 'พ.ย.', 'ธ.ค.'];
const TH_OFFSET_MS = 7 * 3600 * 1000;

/** Times are shown in Thailand time (UTC+7) regardless of the browser's zone. */
function th(iso: string): Date {
  return new Date(new Date(iso).getTime() + TH_OFFSET_MS);
}

export const thaiDate = (iso: string): string => {
  const d = th(iso);
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
};

export const clock = (iso: string): string => {
  const d = th(iso);
  return `${String(d.getUTCHours()).padStart(2, '0')}:${String(d.getUTCMinutes()).padStart(2, '0')}`;
};

export const mmss = (sec: number): string => `${String(Math.floor(sec / 60)).padStart(2, '0')}:${String(Math.round(sec % 60)).padStart(2, '0')}`;

export const num = (v: number, digits = 2): string => v.toFixed(digits);

export const withCsv = (name: string): string => {
  const n = name.trim() || 'vibration_data';
  return n.toLowerCase().endsWith('.csv') ? n : `${n}.csv`;
};

/** Plain CSV from rows; every cell is quoted-escaped, and cells starting with = + - @ are neutralised for spreadsheets. */
export function toCsv(header: string[], rows: (string | number)[][]): string {
  const cell = (v: string | number) => {
    let s = String(v);
    if (/^[=+\-@]/.test(s) && Number.isNaN(Number(s))) s = `'${s}`;
    return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  return [header, ...rows].map((r) => r.map(cell).join(',')).join('\r\n');
}

export function download(filename: string, text: string, type = 'text/csv;charset=utf-8'): void {
  const url = URL.createObjectURL(new Blob(['﻿', text], { type }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
