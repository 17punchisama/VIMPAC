import type { ClassName, Prediction } from './types';

export type VerdictKind = 'agree' | 'disagree' | 'single' | 'none';

export interface Verdict {
  kind: VerdictKind;
  /** the class to show first (agreed class, or the more confident model's class) */
  label: ClassName | null;
  /** which model(s) it comes from */
  from: ('1D-CNN' | 'XGBoost')[];
  /** mean confidence of the models behind `label`, 0..1 */
  confidence: number;
}

/** Combine the two models' latest predictions into one statement. Never hides a disagreement. */
export function verdictOf(cnn: Prediction | null, xgb: Prediction | null): Verdict {
  if (cnn && xgb) {
    if (cnn.label === xgb.label) {
      return { kind: 'agree', label: cnn.label, from: ['1D-CNN', 'XGBoost'], confidence: (cnn.confidence + xgb.confidence) / 2 };
    }
    const lead = cnn.confidence >= xgb.confidence ? { m: '1D-CNN' as const, p: cnn } : { m: 'XGBoost' as const, p: xgb };
    return { kind: 'disagree', label: lead.p.label, from: [lead.m], confidence: lead.p.confidence };
  }
  if (cnn) return { kind: 'single', label: cnn.label, from: ['1D-CNN'], confidence: cnn.confidence };
  if (xgb) return { kind: 'single', label: xgb.label, from: ['XGBoost'], confidence: xgb.confidence };
  return { kind: 'none', label: null, from: [], confidence: 0 };
}

export const CLASS_CODE: Record<ClassName, string> = { Normal: 'N', Unbalance: 'U', 'Foundation looseness': 'L', Others: 'O' };

export interface CauseNote {
  summary: string;
  signature: string;
  checks: string[];
}

/** Plain-language reading of each class. These are likely causes to check, not confirmed faults. */
export const CAUSE_NOTES: Record<ClassName, CauseNote> = {
  Normal: {
    summary: 'The vibration pattern matches a healthy machine.',
    signature: 'Low, steady peaks. No single frequency stands out.',
    checks: ['No action needed. Keep measuring on your normal schedule.'],
  },
  Unbalance: {
    summary: 'Uneven mass on the rotating part is the most likely cause.',
    signature: 'A dominant peak at 1× shaft speed that grows with load or speed, mostly in the radial axes.',
    checks: ['Look for missing balance weights or a damaged blade.', 'Clean dirt or product build-up off the fan or impeller.', 'Check the shaft for bending.'],
  },
  'Foundation looseness': {
    summary: 'A loose or weak base is the most likely cause.',
    signature: '1× with harmonics (2×, 3×…) and often a strong vertical axis.',
    checks: ['Check the torque of the foundation and motor bolts.', 'Look for a soft foot, cracked grout or a cracked frame.', 'Re-measure after tightening.'],
  },
  Others: {
    summary: 'The pattern does not match healthy, unbalance or looseness.',
    signature: 'Could be misalignment, bearing wear, an electrical fault or a sensor problem. The models cannot tell which.',
    checks: ['Check coupling alignment.', 'Listen and feel for bearing noise or heat.', 'Confirm the sensor is firmly mounted, then measure again.'],
  },
};

/** Consecutive latest entries equal to the last one. */
export function streak(labels: (ClassName | null)[]): number {
  if (labels.length === 0) return 0;
  const last = labels[labels.length - 1];
  let n = 0;
  for (let i = labels.length - 1; i >= 0 && labels[i] === last; i -= 1) n += 1;
  return last === null ? 0 : n;
}
