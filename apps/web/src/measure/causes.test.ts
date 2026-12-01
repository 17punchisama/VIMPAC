import { describe, expect, it } from 'vitest';
import { streak, verdictOf } from './causes';
import type { ClassName, Prediction } from './types';

const pred = (label: ClassName, confidence: number): Prediction => ({
  label,
  confidence,
  probs: { Normal: 0, Unbalance: 0, 'Foundation looseness': 0, Others: 0, [label]: confidence },
});

describe('verdictOf', () => {
  it('reports agreement with the mean confidence', () => {
    const v = verdictOf(pred('Unbalance', 0.9), pred('Unbalance', 0.7));
    expect(v).toMatchObject({ kind: 'agree', label: 'Unbalance', from: ['1D-CNN', 'XGBoost'] });
    expect(v.confidence).toBeCloseTo(0.8);
  });

  it('never hides a disagreement and leads with the more confident model', () => {
    const v = verdictOf(pred('Normal', 0.6), pred('Foundation looseness', 0.8));
    expect(v).toMatchObject({ kind: 'disagree', label: 'Foundation looseness', from: ['XGBoost'] });
  });

  it('names the single model that has a result, and handles none', () => {
    expect(verdictOf(null, pred('Others', 0.5))).toMatchObject({ kind: 'single', from: ['XGBoost'] });
    expect(verdictOf(pred('Others', 0.5), null)).toMatchObject({ kind: 'single', from: ['1D-CNN'] });
    expect(verdictOf(null, null)).toMatchObject({ kind: 'none', label: null });
  });
});

describe('streak', () => {
  it('counts the trailing run of the same label', () => {
    expect(streak(['Normal', 'Others', 'Others', 'Others'])).toBe(3);
    expect(streak([])).toBe(0);
    expect(streak(['Normal', null])).toBe(0);
  });
});
