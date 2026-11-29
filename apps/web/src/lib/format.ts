import type { MachineState } from '../api/types';

export const STATE_LABEL: Record<MachineState, string> = {
  normal: 'ปกติ',
  watch: 'เฝ้าระวัง',
  anomaly: 'ผิดปกติ',
  no_data: 'ไม่มีข้อมูลล่าสุด',
};

/** Order used on the home screen: needs attention first. */
export const STATE_ORDER: Record<MachineState, number> = { anomaly: 0, watch: 1, no_data: 2, normal: 3 };

export const SENSITIVITY_LABEL = { low: 'ต่ำ', medium: 'กลาง', high: 'สูง' } as const;

const pad = (n: number) => String(n).padStart(2, '0');

export const TIME_UNSYNCED_TEXT = 'เวลายังไม่ sync';

/**
 * dd/mm hh:mm in the browser's local time, as in the wireframe banners.
 * The API sends null when wall time is unknown (the Pi has no RTC); never render an invalid date.
 */
export function formatDateTime(value: string | number | Date | null | undefined): string {
  if (value === null || value === undefined) return TIME_UNSYNCED_TEXT;
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return TIME_UNSYNCED_TEXT;
  return `${pad(d.getDate())}/${pad(d.getMonth() + 1)} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function formatNumber(n: number | null | undefined, digits = 2): string {
  return n === null || n === undefined || Number.isNaN(n) ? '-' : n.toFixed(digits);
}
