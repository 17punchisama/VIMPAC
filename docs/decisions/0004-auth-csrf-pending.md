# 0004 — การป้องกัน CSRF และ cookie ของ session (ยังไม่ตัดสิน)

สถานะ: **ค้าง รอผู้ใช้ตัดสิน** · ที่มา: docs/reviews/2026-11-27-contracts-consistency.md (ข้อพบ high ข้อ 1)

## บริบท
Dashboard เปิดสู่อินเทอร์เน็ตผ่าน Cloudflare Tunnel และใช้ session cookie (`sessionCookie` ใน contracts/openapi.yaml)
สัญญาปัจจุบันไม่ระบุ HttpOnly/Secure/SameSite, การตรวจ Origin กับ request ที่เปลี่ยนสถานะ (POST/PUT/PATCH/DELETE) หรือกับ WebSocket upgrade ของ `/live`

## ทางเลือกที่เสนอไว้
1. Cookie เข้ม (HttpOnly, Secure, SameSite=Strict) + API ตรวจ Origin/Host (ผู้ตรวจและผมแนะนำ)
2. ข้อ 1 + CSRF token (double-submit)
3. ยังไม่แก้ (ตัวเลือกปัจจุบัน)

## การตัดสินใจ
ผู้ใช้เลือก "ยังไม่แก้ ให้ตัดสินทีหลัง" เมื่อ 2026-11-27 — ไม่มีการเปลี่ยนสัญญา auth

## ผลที่ตามมา
- ต้องตัดสินใจก่อนเริ่มงาน auth ใน backend-api (ขั้น 3.4) และก่อนเปิดใช้งานผ่าน tunnel จริง
- ตาม CLAUDE.md การแก้ส่วนนี้มีผลต่อความปลอดภัย ต้องถามผู้ใช้ก่อน
