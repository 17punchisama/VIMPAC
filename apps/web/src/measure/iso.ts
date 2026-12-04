/**
 * ISO-style vibration severity zones (velocity RMS, mm/s). Reference values only, not an ISO 20816 certification:
 * the MPU-6050 measures roughly 10-200 Hz, narrower than the standard's band.
 * Limits per machine class: [A/B, B/C, C/D].
 */
export type Base = 'rigid' | 'flex';
export type Zone = 'A' | 'B' | 'C' | 'D';
export type Limits = [number, number, number];

export const BASE_LABEL: Record<Base, string> = { rigid: 'Rigid base', flex: 'Flexible base' };

/** ISO 10816-1 Annex B, Class I (small machines): one set of limits, whatever the base. */
const SMALL_MAX_KW = 15;
/** ISO 10816-3: Group 2 is above 15 kW up to 300 kW, Group 1 is above that. */
const GROUP2_MAX_KW = 300;

/** Whether the base type changes the limits for this motor power. */
export const baseMatters = (kw: number) => kw > SMALL_MAX_KW;

export function isoLimits(kw: number, base: Base): Limits {
  if (!baseMatters(kw)) return [0.71, 1.8, 4.5];
  if (kw <= GROUP2_MAX_KW) return base === 'rigid' ? [1.4, 2.8, 4.5] : [2.3, 4.5, 7.1];
  return base === 'rigid' ? [2.3, 4.5, 7.1] : [3.5, 7.1, 11];
}

/** The standard and class the limits come from, with the base only where it was used. */
export function standardText(kw: number, base: Base): string {
  if (!baseMatters(kw)) return 'ISO 10816-1 Class I (up to 15 kW)';
  const group = kw <= GROUP2_MAX_KW ? 'Group 2 (15–300 kW)' : 'Group 1 (above 300 kW)';
  return `ISO 10816-3 ${group} · ${BASE_LABEL[base]}`;
}

export function zoneOf(v: number, limits: Limits): Zone {
  return v < limits[0] ? 'A' : v < limits[1] ? 'B' : v < limits[2] ? 'C' : 'D';
}

export const ZONES: Record<Zone, { text: string; hint: string; color: string; bg: string; ink: string }> = {
  A: { text: 'Good', hint: 'Good: fine for continuous operation', color: '#2E9E4F', bg: '#E3F4E8', ink: '#1E6B35' },
  B: { text: 'Acceptable', hint: 'Acceptable: fine for long-term operation', color: '#E3C21C', bg: '#FFF6CC', ink: '#6B5500' },
  C: { text: 'Unsatisfactory', hint: 'Unsatisfactory: plan an inspection', color: '#EF8A1E', bg: '#FFE8D1', ink: '#8A4300' },
  D: { text: 'Unacceptable', hint: 'Unacceptable: inspect as soon as possible', color: '#D7392B', bg: '#FCE1DE', ink: '#A1261A' },
};

export const ZONE_ORDER: Zone[] = ['A', 'B', 'C', 'D'];

/** Text for the "criteria that will be used" card in the setup form. */
export function classText(kw: number | null, base: Base, custom: number | null): string {
  if (custom) return `Using custom limit ${custom} mm/s`;
  if (kw === null || Number.isNaN(kw)) return `Enter motor power to pick a class · showing ${standardText(0, base)}`;
  return standardText(kw, base);
}

export interface ZoneRow {
  z: string;
  desc: string;
  range: string;
  zone?: Zone;
}

export function zoneRows(limits: Limits, custom: number | null): ZoneRow[] {
  if (custom) {
    return [
      { z: 'Pass', desc: 'Below limit', range: `< ${custom}` },
      { z: 'Over', desc: 'Above limit', range: `≥ ${custom}` },
    ];
  }
  return ZONE_ORDER.map((z, i) => ({
    z,
    zone: z,
    desc: ZONES[z].text,
    range: i === 0 ? `< ${limits[0]}` : i === 3 ? `≥ ${limits[2]}` : `${limits[i - 1]} – ${limits[i]}`,
  }));
}

export function formatDelta(d: number): string {
  const x = Math.round(d * 10) / 10;
  return x > 0 ? `↑ ${x.toFixed(1)}` : x < 0 ? `↓ ${Math.abs(x).toFixed(1)}` : 'steady';
}

/** Status is always conveyed with the arrow/word, colour only reinforces it. */
export function deltaTone(d: number): 'worse' | 'better' | 'same' {
  return d >= 0.3 ? 'worse' : d <= -0.3 ? 'better' : 'same';
}
