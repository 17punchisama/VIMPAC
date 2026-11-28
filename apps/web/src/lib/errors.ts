import { ApiError } from '../api/client';

export const FORBIDDEN_ORIGIN_TEXT =
  'อุปกรณ์ปฏิเสธคำขอนี้ เพราะที่อยู่ที่ใช้เปิดหน้าเว็บไม่อยู่ในรายการที่อนุญาต กรุณาเปิดผ่านที่อยู่ที่ผู้ดูแลตั้งไว้แล้วลองใหม่';

/** Thai text for the login screen. 401 = wrong credentials (or backoff wait); 429 = per-IP rate limit. */
export function loginErrorMessage(err: unknown): string {
  if (!(err instanceof ApiError)) return 'เข้าสู่ระบบไม่สำเร็จ';
  if (err.kind === 'network') return 'ติดต่ออุปกรณ์ไม่ได้ ตรวจสอบการเชื่อมต่อแล้วลองใหม่';
  if (err.status === 401) return 'ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง หากลองผิดหลายครั้งอาจต้องรอสักครู่ก่อนลองใหม่';
  if (err.status === 429) {
    const s = err.retryAfterSec;
    return s !== undefined
      ? `พยายามเข้าสู่ระบบบ่อยเกินไป กรุณารออีก ${s} วินาทีแล้วลองใหม่`
      : 'พยายามเข้าสู่ระบบบ่อยเกินไป กรุณารอสักครู่แล้วลองใหม่';
  }
  if (err.status === 403 && err.code === 'forbidden_origin') return FORBIDDEN_ORIGIN_TEXT;
  return err.message;
}
