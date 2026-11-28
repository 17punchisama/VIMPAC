import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { parseHash } from '../lib/router';
import { formatDateTime } from '../lib/format';
import { Banners } from './Banners';
import { AXIS_DASH, LineChart } from './LineChart';
import { StatusBadge } from './StatusBadge';

describe('StatusBadge', () => {
  it.each([
    ['normal', 'ปกติ'],
    ['watch', 'เฝ้าระวัง'],
    ['anomaly', 'ผิดปกติ'],
    ['no_data', 'ไม่มีข้อมูลล่าสุด'],
  ] as const)('shows %s as Thai text', (state, text) => {
    render(<StatusBadge state={state} />);
    expect(screen.getByText(text, { exact: false })).toBeInTheDocument();
    expect(document.querySelector(`.badge--${state}`)).not.toBeNull();
  });
});

describe('Banners', () => {
  it('shows nothing when online and synced', () => {
    const { container } = render(<Banners offline={false} lastOkAt={null} timeSynced={true} />);
    expect(container.querySelector('.banner')).toBeNull();
  });

  it('shows the offline banner with the last time data was received', () => {
    const at = new Date(2026, 10, 28, 9, 5).getTime();
    render(<Banners offline lastOkAt={at} timeSynced={true} />);
    expect(screen.getByRole('alert')).toHaveTextContent('ติดต่ออุปกรณ์ไม่ได้ · แสดงข้อมูลล่าสุดที่ได้รับเมื่อ 28/11 09:05');
  });

  it('says so when no data was ever received', () => {
    render(<Banners offline lastOkAt={null} timeSynced={undefined} />);
    expect(screen.getByRole('alert')).toHaveTextContent('ยังไม่เคยได้รับข้อมูล');
  });

  it('shows the unsynced-time banner and lets the user dismiss it', async () => {
    render(<Banners offline={false} lastOkAt={null} timeSynced={false} />);
    expect(screen.getByRole('status')).toHaveTextContent('เวลาของอุปกรณ์ยังไม่ sync ข้อมูลช่วงนี้อาจมีเวลาคลาดเคลื่อน');
    await userEvent.click(screen.getByRole('button', { name: 'ปิด' }));
    expect(screen.queryByRole('status')).toBeNull();
  });
});

describe('LineChart', () => {
  it('draws one polyline per series with different dash patterns and a text legend', () => {
    const v = [0, 1, 0, -1];
    const { container } = render(
      <LineChart
        series={['x', 'y', 'z'].map((a) => ({ id: a, label: `แกน ${a.toUpperCase()}`, values: v, dash: AXIS_DASH[a] }))}
        xMin={0}
        xMax={10}
        xLabel="เวลา"
        yLabel="g"
        ariaLabel="ทดสอบ"
        threshold={{ value: 0.5, label: 'เกณฑ์เตือน' }}
      />,
    );
    expect(screen.getByRole('img', { name: 'ทดสอบ' })).toBeInTheDocument();
    const lines = container.querySelectorAll('polyline');
    expect(lines).toHaveLength(3);
    expect(new Set([...lines].map((l) => l.getAttribute('stroke-dasharray'))).size).toBe(3);
    expect(screen.getByText('แกน Y')).toBeInTheDocument();
    expect(screen.getAllByText('เกณฑ์เตือน').length).toBeGreaterThan(0);
  });
});

describe('helpers', () => {
  it('parses hash routes', () => {
    expect(parseHash('')).toEqual({ name: 'home' });
    expect(parseHash('#/m/3')).toEqual({ name: 'machine', id: 3, tab: 'overview' });
    expect(parseHash('#/m/3/history')).toEqual({ name: 'machine', id: 3, tab: 'history' });
    expect(parseHash('#/m/3/unknown')).toEqual({ name: 'machine', id: 3, tab: 'overview' });
  });

  it('formats dates as dd/mm hh:mm', () => {
    expect(formatDateTime(new Date(2026, 0, 5, 7, 3))).toBe('05/01 07:03');
    expect(formatDateTime(null)).toBe('เวลายังไม่ sync');
  });
});
