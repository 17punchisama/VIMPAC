const pad = (n: number) => String(n).padStart(2, '0');

export const TIME_UNSYNCED_TEXT = 'Clock not synced';

/**
 * dd/mm hh:mm in the browser's local time.
 * The API sends null when wall time is unknown (the Pi has no RTC); never render an invalid date.
 */
export function formatDateTime(value: string | number | Date | null | undefined): string {
  if (value === null || value === undefined) return TIME_UNSYNCED_TEXT;
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return TIME_UNSYNCED_TEXT;
  return `${pad(d.getDate())}/${pad(d.getMonth() + 1)} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
