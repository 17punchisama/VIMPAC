import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it } from 'vitest';
import { App } from './App';
import { connection, tracked } from './api/connection';
import { createMockApi, DEMO_PASSWORD, DEMO_USER, type Scenario } from './api/mock';
import { ApiProvider } from './context';

function setup(scenario: Scenario = 'normal', hash = '#/devices') {
  window.location.hash = hash;
  connection.reset();
  const h = createMockApi({ scenario, liveIntervalMs: 50 });
  render(
    <ApiProvider value={{ api: tracked(h.api), live: h.live, mock: h }}>
      <App />
    </ApiProvider>,
  );
  return h;
}

async function login() {
  await userEvent.type(await screen.findByLabelText('ชื่อผู้ใช้'), DEMO_USER);
  await userEvent.type(screen.getByLabelText('รหัสผ่าน'), DEMO_PASSWORD);
  await userEvent.click(screen.getByRole('button', { name: 'เข้าสู่ระบบ' }));
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe('authentication gate', () => {
  it('shows only the login screen without a session, even for a machine URL', async () => {
    setup('normal', '#/m/1/overview');
    expect(await screen.findByText('เข้าสู่ระบบเพื่อดูการสั่นของเครื่องจักรทุกเครื่อง')).toBeInTheDocument();
    expect(screen.queryByText('ภาพรวม')).toBeNull();
    expect(screen.queryByText(/เครื่อง A/)).toBeNull();
  });

  it('shows a Thai error for wrong credentials', async () => {
    setup();
    await userEvent.type(await screen.findByLabelText('ชื่อผู้ใช้'), 'demo');
    await userEvent.type(screen.getByLabelText('รหัสผ่าน'), 'nope');
    await userEvent.click(screen.getByRole('button', { name: 'เข้าสู่ระบบ' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง');
  });

  it('shows a wait hint when a lockout answers 401, and the rate-limit text with Retry-After on 429', async () => {
    const h = setup();
    h.setRateLimit(20);
    await userEvent.type(await screen.findByLabelText('ชื่อผู้ใช้'), DEMO_USER);
    await userEvent.type(screen.getByLabelText('รหัสผ่าน'), DEMO_PASSWORD);
    await userEvent.click(screen.getByRole('button', { name: 'เข้าสู่ระบบ' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('รออีก 20 วินาที');
    h.setRateLimit(null);
    await userEvent.click(screen.getByRole('button', { name: 'เข้าสู่ระบบ' }));
    expect(await screen.findByText('เครื่องจักรทั้งหมดของอุปกรณ์นี้')).toBeInTheDocument();
  });

  it('logs in, leaves nothing in web storage, and logs out again', async () => {
    setup();
    await login();
    expect(await screen.findByText('เครื่องจักรทั้งหมดของอุปกรณ์นี้')).toBeInTheDocument();
    expect(localStorage.length).toBe(0);
    expect(sessionStorage.length).toBe(0);
    await userEvent.click(screen.getByRole('button', { name: 'ออกจากระบบ' }));
    expect(await screen.findByLabelText('ชื่อผู้ใช้')).toBeInTheDocument();
  });

  it('shows the offline banner and a retry button when the device cannot be reached at start', async () => {
    setup('offline');
    expect(await screen.findByRole('alert')).toHaveTextContent('ออฟไลน์');
    expect(screen.getByRole('button', { name: 'ลองเชื่อมต่อใหม่' })).toBeInTheDocument();
  });
});

describe('home', () => {
  it('lists the machines with the attention order, text statuses and the sensor owner', async () => {
    setup('anomaly');
    await login();
    const cards = await screen.findAllByRole('listitem');
    expect(cards).toHaveLength(4);
    expect(within(cards[0]).getByText('ผิดปกติ')).toBeInTheDocument();
    expect(within(cards[0]).getByText('เซ็นเซอร์ติดอยู่ที่เครื่องนี้')).toBeInTheDocument();
    for (const c of cards.slice(1)) expect(within(c).getByText('ไม่มีข้อมูลล่าสุด')).toBeInTheDocument();
    expect(within(cards[1]).getByText(/ไม่มีข้อมูลตั้งแต่/)).toBeInTheDocument();
    expect(within(cards[3]).getByText('ยังไม่เคยมีข้อมูล')).toBeInTheDocument();
  });

  it('shows summary counts and the empty text for a filter with no machines', async () => {
    setup('normal');
    await login();
    await screen.findAllByRole('listitem');
    await userEvent.click(screen.getByRole('button', { name: 'ผิดปกติ' }));
    expect(screen.getByText('ไม่มีอุปกรณ์ในสถานะนี้')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'ไม่มีข้อมูลล่าสุด' }));
    expect(screen.getAllByRole('listitem')).toHaveLength(3);
  });

  it('adds a machine by name and can mount the sensor on it after confirming', async () => {
    const h = setup();
    await login();
    await screen.findAllByRole('listitem');
    await userEvent.click(screen.getByRole('button', { name: 'เพิ่มเครื่องจักร' }));
    await userEvent.type(screen.getByLabelText('ชื่อเครื่องจักร'), 'เครื่อง E');
    await userEvent.click(screen.getByRole('button', { name: 'บันทึก' }));
    const notice = await screen.findByText(/เพิ่มเครื่อง/, { selector: 'p' });
    await userEvent.click(within(notice.closest('[role="status"]') as HTMLElement).getByRole('button', { name: 'ติดเซ็นเซอร์ที่เครื่องนี้' }));
    expect(screen.getByRole('alertdialog')).toHaveTextContent('ต้องเก็บ baseline ใหม่');
    await userEvent.click(screen.getByRole('button', { name: 'ยืนยันย้ายเซ็นเซอร์' }));
    await screen.findAllByRole('listitem');
    const ms = await h.api.listMachines();
    expect(ms.filter((m) => m.active)).toHaveLength(1);
    expect(ms.find((m) => m.active)?.name).toBe('เครื่อง E');
  });

  it('shows the unsynced time banner for the time_unsynced scenario', async () => {
    setup('time_unsynced');
    await login();
    expect(await screen.findByText(/เวลาของอุปกรณ์ยังไม่ sync/)).toBeInTheDocument();
  });
});

describe('machine tabs', () => {
  it('shows the five tabs and the overview of the active machine', async () => {
    setup('watch', '#/m/1/overview');
    await login();
    const nav = await screen.findByRole('navigation', { name: 'เมนูของเครื่องจักร' });
    expect(within(nav).getAllByRole('link').map((a) => a.textContent)).toEqual(['ภาพรวม', 'Live', 'Baseline', 'ประวัติ', 'ตั้งค่า']);
    expect(await screen.findByText('คะแนนความผิดปกติ', { selector: 'h2' })).toBeInTheDocument();
    expect(await screen.findByText('ความถี่เด่น')).toBeInTheDocument();
    expect(screen.getByText('Crest factor')).toBeInTheDocument();
    expect(screen.getByText('Kurtosis')).toBeInTheDocument();
    expect(screen.getAllByText('เฝ้าระวัง').length).toBeGreaterThan(0);
    expect(await screen.findByText('ข้อมูลอุปกรณ์')).toBeInTheDocument();
  });

  it('a machine without the sensor shows no_data, not offline, and offers to mount the sensor', async () => {
    setup('normal', '#/m/3/overview');
    await login();
    expect(await screen.findByText(/เซ็นเซอร์ยังไม่ได้ติดที่/)).toBeInTheDocument();
    expect(screen.queryByText('ออฟไลน์')).toBeNull();
    expect(screen.getByRole('button', { name: 'ติดเซ็นเซอร์ที่เครื่องนี้' })).toBeInTheDocument();
  });

  it('live: pauses and resumes, and picks an axis', async () => {
    setup('normal', '#/m/1/live');
    await login();
    expect(await screen.findByText('คลื่นสัญญาณ (time domain)')).toBeInTheDocument();
    expect(screen.getByText('สเปกตรัม (FFT)')).toBeInTheDocument();
    expect(document.querySelectorAll('polyline[data-series]').length).toBe(6);
    await userEvent.click(screen.getByRole('button', { name: 'แกน Y' }));
    expect(document.querySelectorAll('polyline[data-series="y"]').length).toBe(2);
    expect(document.querySelectorAll('polyline[data-series="x"]').length).toBe(0);
    await userEvent.click(screen.getByRole('button', { name: 'หยุด' }));
    expect(screen.getByRole('button', { name: 'เล่นต่อ' })).toBeInTheDocument();
    expect(screen.getByText(/หยุดการแสดงผลชั่วคราว/)).toBeInTheDocument();
  });

  it('baseline: walks idle/collecting/ready states from the wireframe', async () => {
    setup('normal', '#/m/1/baseline');
    await login();
    expect(await screen.findByText(/สร้าง baseline แล้ว/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'เก็บ baseline ใหม่' }));
    expect(await screen.findByText(/อย่าเปลี่ยนโหมดการทำงานของเครื่อง/)).toBeInTheDocument();
    expect(screen.getByText(/จำนวนหน้าต่างที่เก็บได้/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'ยกเลิก' }));
    expect(await screen.findByRole('button', { name: 'เริ่มเก็บ baseline' })).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'เริ่มเก็บ baseline' }));
    await userEvent.click(await screen.findByRole('button', { name: 'หยุดและสร้าง baseline' }));
    expect(await screen.findByText(/สร้าง baseline แล้ว/)).toBeInTheDocument();
  });

  it('baseline: ML detector shows the active model name and version', async () => {
    setup('normal', '#/m/1/baseline');
    await login();
    // The chip is rendered disabled until the detector settings arrive; clicking it earlier is a silent no-op.
    const ml = await screen.findByRole('button', { name: 'ML' });
    await waitFor(() => expect(ml).toBeEnabled());
    await userEvent.click(ml);
    expect(await screen.findByText('โมเดลที่ใช้งาน: model.onnx · version 0.1.0')).toBeInTheDocument();
  });

  it('history: selects an event, marks a false alarm, and disables raw download without raw data', async () => {
    setup('normal', '#/m/1/history');
    await login();
    const rows = await screen.findAllByRole('button', { name: /ความผิดปกติ|ข้อผิดพลาดของระบบ/ });
    await userEvent.click(rows[0]);
    const detail = screen.getByLabelText('รายละเอียดเหตุการณ์');
    expect(within(detail).getByText(/เวลายังไม่ sync/)).toBeInTheDocument();
    expect(within(detail).getByRole('button', { name: 'ดาวน์โหลด raw (CSV)' })).toBeEnabled();
    await userEvent.click(within(detail).getByRole('button', { name: /ทำเครื่องหมาย “เตือนผิด”/ }));
    expect(await within(screen.getByLabelText('รายละเอียดเหตุการณ์')).findByText('ทำเครื่องหมายแล้ว')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: 'มีข้อมูล raw' }));
    await userEvent.click(screen.getByRole('button', { name: 'เตือนผิด' }));
    await userEvent.click((await screen.findAllByRole('button', { name: /ความผิดปกติ/ }))[1]);
    expect(within(screen.getByLabelText('รายละเอียดเหตุการณ์')).getByRole('button', { name: 'ดาวน์โหลด raw (CSV)' })).toBeDisabled();
  });

  it('settings: sensor warning, users note, network status', async () => {
    setup('normal', '#/m/1/settings');
    await login();
    expect(await screen.findByText(/MPU6050 มีข้อจำกัดด้าน bandwidth/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('tab', { name: 'ผู้ใช้' }));
    expect(await screen.findByText('ผู้ใช้ทุกคนมีสิทธิ์เท่ากัน')).toBeInTheDocument();
    await userEvent.click(screen.getByRole('tab', { name: 'เครือข่าย' }));
    expect(await screen.findByText(/เชื่อมต่อแล้ว \(VIMPAC-Factory\)/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'เปลี่ยน Wi-Fi (stretch goal)' })).toBeDisabled();
  });
});
