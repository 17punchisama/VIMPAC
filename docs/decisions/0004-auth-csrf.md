# 0004 — การป้องกัน CSRF และ cookie ของ session

สถานะ: **ตัดสินแล้ว 2026-11-28 (ทางเลือกที่ 1)** · ที่มา: docs/reviews/2026-11-27-contracts-consistency.md (ข้อพบ high ข้อ 1)

## บริบท
Dashboard เปิดสู่อินเทอร์เน็ตผ่าน Cloudflare Tunnel และใช้ session cookie (`sessionCookie` ใน contracts/openapi.yaml)
สัญญาปัจจุบันไม่ระบุ HttpOnly/Secure/SameSite, การตรวจ Origin กับ request ที่เปลี่ยนสถานะ (POST/PUT/PATCH/DELETE) หรือกับ WebSocket upgrade ของ `/live`

## ทางเลือกที่เสนอไว้
1. Cookie เข้ม (HttpOnly, Secure, SameSite=Strict) + API ตรวจ Origin/Host (ผู้ตรวจและผมแนะนำ)
2. ข้อ 1 + CSRF token (double-submit)
3. ยังไม่แก้ (ตัวเลือกปัจจุบัน)

## การตัดสินใจ
- 2026-11-27: ผู้ใช้เลือก "ยังไม่แก้ ให้ตัดสินทีหลัง"
- 2026-11-28: ผู้ใช้เลือก **ทางเลือกที่ 1** คือ cookie เข้ม (HttpOnly, Secure, SameSite=Strict) + API ตรวจ Origin/Host
  - ตรวจกับ request ที่เปลี่ยนสถานะ (POST/PUT/PATCH/DELETE) และกับ WebSocket upgrade ของ `/live`
  - Origin ที่ยอมรับ ต้องตรงกับ host ของเครื่องนี้เอง (ตั้งค่าได้ผ่าน env) ไม่ยอมรับ subdomain พี่น้องใน `*.vimpac.site` เพราะ SameSite ไม่กันกรณีนั้น
  - ยังไม่ทำ CSRF token (ทางเลือกที่ 2) เพิ่มได้ภายหลังถ้าต้องการชั้นป้องกันเพิ่ม
  - การเปลี่ยนสัญญา (openapi.yaml) ต้องแยก commit และแจ้งผู้ใช้

## ผลที่ตามมา
- backend-api ต้องใช้พฤติกรรมนี้ใน `apps/api` และให้สัญญาตรงกับโค้ด
- ต้องทดสอบ: คำขอเปลี่ยนสถานะและ `/live` ที่ Origin ต่างโดเมนถูกปฏิเสธ
- Secure cookie ต้องเปิดเมื่อใช้ผ่าน tunnel (HTTPS) เรื่องที่ยังเปิดอยู่: การเชื่อม IP ของผู้ใช้หลัง tunnel (`CF-Connecting-IP`) และ lockout เป็นเรื่องแยก
