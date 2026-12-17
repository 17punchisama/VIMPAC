import { AuthProvider, useAuth } from './auth';
import { useRoute } from './lib/router';
import { Calibration } from './measure/Calibration';
import { Collect } from './measure/Collect';
import { Dashboard } from './measure/Dashboard';
import { Diagnosis } from './measure/Diagnosis';
import { History } from './measure/History';
import { Measure } from './measure/Measure';
import { Motion } from './measure/Motion';
import { Network } from './measure/Network';
import { Settings } from './measure/Settings';
import { Shell } from './measure/Shell';
import { Login } from './pages/Login';

function Gate() {
  const { status, retry } = useAuth();
  const route = useRoute();

  if (status === 'loading') return <p className="page" role="status">Loading…</p>;
  if (status === 'unreachable') {
    return (
      <main className="page">
        <div className="banner banner--offline" role="alert">
          <strong>Offline</strong>
          <span>Cannot reach the device. No data has been received from it yet.</span>
        </div>
        <button type="button" className="btn btn--primary" onClick={retry}>
          Try again
        </button>
      </main>
    );
  }
  // Every page assumes authentication: nothing but the login screen renders without a session.
  if (status === 'anon') return <Login />;
  return (
    <Shell route={route}>
      {route.name === 'measure' ? (
        <Measure />
      ) : route.name === 'diagnosis' ? (
        <Diagnosis />
      ) : route.name === 'collect' ? (
        <Collect />
      ) : route.name === 'history' ? (
        <History />
      ) : route.name === 'calibration' ? (
        <Calibration />
      ) : route.name === 'motion' ? (
        <Motion />
      ) : route.name === 'network' ? (
        <Network />
      ) : route.name === 'settings' ? (
        <Settings />
      ) : (
        <Dashboard />
      )}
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
