import type { Tab } from '../lib/router';
import { useShellData } from '../shell';
import { Baseline } from './Baseline';
import { History } from './History';
import { Live } from './Live';
import { Overview } from './Overview';
import { Settings } from './Settings';

export function MachineLayout({ id, tab }: { id: number; tab: Tab }) {
  const { machines } = useShellData();
  if (!machines.data) return machines.error ? <p className="notice">โหลดข้อมูลเครื่องจักรไม่ได้: {machines.error.message}</p> : <p>กำลังโหลด…</p>;
  const machine = machines.data.find((m) => m.id === id);
  if (!machine) {
    return (
      <p className="notice">
        ไม่พบเครื่องจักรนี้ <a href="#/">กลับไปหน้ารวม</a>
      </p>
    );
  }
  switch (tab) {
    case 'overview':
      return <Overview machine={machine} />;
    case 'live':
      return <Live machine={machine} />;
    case 'baseline':
      return <Baseline machine={machine} />;
    case 'history':
      return <History machine={machine} />;
    case 'settings':
      return <Settings />;
  }
}
