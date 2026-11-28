import { AuthProvider, useAuth } from './auth';
import { useRoute } from './lib/router';
import { Shell } from './shell';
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
  return <Shell route={route}>{route.name === 'home' ? <Home /> : <MachineLayout id={route.id} tab={route.tab} />}</Shell>;
}

export function App() {
  return (
    <AuthProvider>
      <Gate />
    </AuthProvider>
  );
}
