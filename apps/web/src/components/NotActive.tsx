import { useState } from 'react';
import type { Machine } from '../api/types';
import { useApiClient } from '../context';
import { errorMessage } from '../hooks';
import { useShellData } from '../shell';

/** Shown on tabs that need live data when the sensor is mounted on another machine (ADR 0002). */
export function NotActive({ machine, what }: { machine: Machine; what: string }) {
  const api = useApiClient();
  const { machines, summary, status } = useShellData();
  const [msg, setMsg] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  return (
    <div className="card notice" role="status">
      <h2>ไม่มีข้อมูลล่าสุด</h2>
      <p>
        เซ็นเซอร์ยังไม่ได้ติดที่ <strong>{machine.name}</strong> จึงไม่มี{what} เซ็นเซอร์ติดได้ทีละเครื่อง
        (เครื่องที่ไม่ได้ติดเซ็นเซอร์ไม่ได้ออฟไลน์ แต่ไม่มีข้อมูลใหม่)
      </p>
      {confirm ? (
        <>
          <p>ย้ายเซ็นเซอร์มาที่เครื่องนี้? เครื่องที่ติดอยู่จะไม่มีข้อมูลล่าสุด และต้องเก็บ baseline ใหม่เมื่อเปลี่ยนตำแหน่งติดตั้ง</p>
          <div className="actions">
            <button
              type="button"
              className="btn btn--primary"
              onClick={async () => {
                try {
                  await api.activateMachine(machine.id);
                  setConfirm(false);
                  machines.reload();
                  summary.reload();
                  status.reload();
                } catch (e) {
                  setMsg(errorMessage(e));
                }
              }}
            >
              ยืนยันย้ายเซ็นเซอร์
            </button>
            <button type="button" className="btn" onClick={() => setConfirm(false)}>
              ยกเลิก
            </button>
          </div>
        </>
      ) : (
        <button type="button" className="btn btn--primary" onClick={() => setConfirm(true)}>
          ติดเซ็นเซอร์ที่เครื่องนี้
        </button>
      )}
      {msg && (
        <p className="form-error" role="alert">
          {msg}
        </p>
      )}
    </div>
  );
}
