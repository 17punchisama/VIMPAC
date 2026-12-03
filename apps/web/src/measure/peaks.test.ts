import { describe, expect, it } from 'vitest';
import { findPeaks } from './peaks';

const hz = [0, 0.5, 1, 1.5, 24.5, 25, 25.5, 40, 50, 60];
const amp = [0, 9, 0.1, 0.1, 1, 3, 1, 0.1, 0.8, 0.1];

describe('findPeaks', () => {
  it('lists peaks reaching the threshold, strongest first, ignoring drift below 1 Hz', () => {
    expect(findPeaks(hz, amp, 0.5)).toEqual([
      { hz: 25, amplitude: 3 },
      { hz: 50, amplitude: 0.8 },
    ]);
    expect(findPeaks(hz, amp, 1)).toEqual([{ hz: 25, amplitude: 3 }]);
    expect(findPeaks(hz, amp, 5)).toEqual([]);
  });

  it('merges maxima closer than 1 Hz into the strongest', () => {
    expect(findPeaks([10, 10.25, 10.5, 10.75, 11], [0.1, 2, 1, 1.5, 0.1], 0.5)).toEqual([{ hz: 10.25, amplitude: 2 }]);
  });
});
