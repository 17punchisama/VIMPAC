import { useState } from 'react';
import { SCENARIOS, type Scenario } from '../api/mock/scenarios';
import { useApiBundle } from '../context';

const LABEL: Record<Scenario, string> = {
  normal: 'ปกติ',
  watch: 'เฝ้าระวัง',
  anomaly: 'ผิดปกติ',
  offline: 'ออฟไลน์ (ติดต่อไม่ได้)',
  no_data: 'ไม่มีข้อมูลล่าสุด',
  time_unsynced: 'เวลายังไม่ sync',
};

/** Only rendered in VITE_API_MODE=mock: switches the in-repo mock scenario at runtime. */
export function MockSwitcher() {
  const { mock } = useApiBundle();
  const [value, setValue] = useState<Scenario>(mock?.getScenario() ?? 'normal');
  if (!mock) return null;
  return (
    <div className="mock-switcher">
      <label>
        โหมดจำลอง (mock)
        <select
          value={value}
          onChange={(e) => {
            const s = e.target.value as Scenario;
            mock.setScenario(s);
            setValue(s);
          }}
        >
          {SCENARIOS.map((s) => (
            <option key={s} value={s}>
              {LABEL[s]}
            </option>
          ))}
        </select>
      </label>
    </div>
  );
}
