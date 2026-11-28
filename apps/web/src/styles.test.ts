import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

const css = readFileSync(resolve(process.cwd(), 'src/styles.css'), 'utf8');

function vars(): Record<string, string> {
  const out: Record<string, string> = {};
  for (const m of css.matchAll(/--([a-z-]+):\s*(#[0-9a-fA-F]{6})/g)) out[m[1]] = m[2];
  return out;
}

function luminance(hex: string): number {
  const c = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
  return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
}
export function contrast(a: string, b: string): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

describe('styles', () => {
  const v = vars();

  it('keeps text colour pairs at 4.5:1 or better', () => {
    const pairs: [string, string][] = [
      ['text', 'bg'], ['text', 'surface'], ['muted', 'surface'], ['muted', 'bg'],
      ['on-primary', 'primary'], ['primary', 'surface'], ['primary', 'bg'],
      ['ok', 'surface'], ['warn', 'surface'], ['danger', 'surface'],
      ['warn', 'warn-bg'], ['danger', 'danger-bg'], ['text', 'info-bg'], ['primary', 'info-bg'],
      ['muted', 'info-bg'],
    ];
    for (const [fg, bg] of pairs) {
      expect(contrast(v[fg], v[bg]), `${fg} on ${bg}`).toBeGreaterThanOrEqual(4.5);
    }
  });

  it('uses a 44px minimum tap target for buttons, tabs and inputs', () => {
    expect(css).toMatch(/--tap:\s*44px/);
    for (const sel of ['.btn', '.tab', 'input, select']) {
      const block = css.slice(css.indexOf(sel + ' {'));
      expect(block.slice(0, block.indexOf('}')), sel).toMatch(/min-height:\s*var\(--tap\)/);
    }
  });

  it('gives each machine state a different border style, not only a colour', () => {
    const styles = ['normal', 'watch', 'anomaly', 'no_data'].map((s) => {
      const m = new RegExp(`\\.badge--${s} \\{[^}]*border:\\s*([^;]+);`).exec(css);
      return m?.[1].replace(/#[0-9a-f]{6}|var\(--[a-z-]+\)/gi, '').trim();
    });
    expect(new Set(styles).size).toBe(4);
  });

  it('does not reference remote fonts or scripts', () => {
    expect(css).not.toMatch(/https?:\/\//);
    expect(css).not.toMatch(/@import/);
  });
});
