export interface Peak {
  hz: number;
  amplitude: number;
}

/** Below this the integrated velocity is mostly drift, not machine vibration. */
export const MIN_PEAK_HZ = 1;
/** Local maxima closer than this belong to one peak (the Hann window spreads a tone over a few bins). */
const MERGE_HZ = 1;

/** Spectrum peaks reaching the threshold, strongest first. */
export function findPeaks(hz: number[], amplitude: number[], threshold: number): Peak[] {
  const candidates: Peak[] = [];
  for (let i = 1; i < hz.length; i++) {
    const a = amplitude[i];
    if (hz[i] < MIN_PEAK_HZ || a < threshold || a <= amplitude[i - 1] || a < (amplitude[i + 1] ?? 0)) continue;
    candidates.push({ hz: hz[i], amplitude: a });
  }
  const kept: Peak[] = [];
  for (const p of candidates.sort((a, b) => b.amplitude - a.amplitude)) {
    if (kept.every((k) => Math.abs(k.hz - p.hz) >= MERGE_HZ)) kept.push(p);
  }
  return kept;
}
