import { AuthProvider, useAuth } from './auth';
import { useRoute } from './lib/router';
import { Shell as LegacyShell } from './shell';
import { Collect } from './measure/Collect';
import { Dashboard } from './measure/Dashboard';
import { Measure } from './measure/Measure';
import { Network } from './measure/Network';
import { Shell } from './measure/Shell';
import { Home } from './pages/Home';
import { Login } from './pages/Login';
import { MachineLayout } from './pages/MachineLayout';

function Gate() {
  const { status, retry } = useAuth();
  const route = useRoute();

  if (status === 'loading') return <p className="page" role="status">กำลังโหลด…</p>;
  if (status === 'unreachable') {
    return (
      <main className="page">
        <div className="banner banner--offline" role="alert">
          <strong>ออฟไลน์</strong>
          <span>ติดต่ออุปกรณ์ไม่ได้ ยังไม่เคยได้รับข้อมูลจากอุปกรณ์</span>
        </div>
        <button type="button" className="btn btn--primary" onClick={retry}>
          ลองเชื่อมต่อใหม่
        </button>
      </main>
    );
  }
  // Every page assumes authentication: nothing but the login screen renders without a session.
  if (status === 'anon') return <Login />;
  // Anomaly-detector screens built on the existing contract stay reachable (#/devices, #/m/<id>/<tab>).
  if (route.name === 'machine') return <LegacyShell route={route}><MachineLayout id={route.id} tab={route.tab} /></LegacyShell>;
  if (route.name === 'devices') return <LegacyShell route={route}><Home /></LegacyShell>;
  return (
    <Shell route={route}>
      {route.name === 'measure' ? <Measure /> : route.name === 'collect' ? <Collect /> : route.name === 'network' ? <Network /> : <Dashboard focusHistory={route.name === 'history'} />}
    </Shell>
  );
}

export function App() {
  return (
    <AuthProvider>
      <Gate />
    </AuthProvider>
  );
}
