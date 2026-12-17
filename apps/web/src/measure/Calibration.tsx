import { useApi } from '../hooks';
import { useMeasure } from './context';
import { NoiseProfile } from './NoiseProfile';
import { Reference } from './Reference';
import { PageHeader } from './Shell';

const SUBTITLE = 'Calibrate the main sensor (GY-521 / MPU-6050): its noise profile, and a check of its accuracy against a reference sensor.';

export function Calibration() {
  const measure = useMeasure();
  const profile = useApi(() => measure.profile(), [measure]);

  if (profile.data && profile.data.role !== 'super_admin') {
    return (
      <>
        <PageHeader title="Calibration" subtitle={SUBTITLE} />
        <p className="vz-note vz-note--bad" role="alert">
          This page is for Super admins only
        </p>
      </>
    );
  }

  return (
    <>
      <PageHeader title="Calibration" subtitle={SUBTITLE}>
        <span className="vz-tag vz-tag--gold">Super admin only</span>
      </PageHeader>
      {profile.data && (
        <>
          <NoiseProfile />
          <Reference />
        </>
      )}
    </>
  );
}
