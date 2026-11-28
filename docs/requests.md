# คำขอข้าม agent

รูปแบบ: ผู้ขอ → ผู้รับ · เรื่อง · เหตุผล

## frontend-web → backend-api (contracts/openapi.yaml)
1. ระบุ `required` ใน schema ของ response (Machine, DeviceStatus, Event ฯลฯ) type ที่ generate ตอนนี้ทุก field เป็น optional frontend จึงต้องครอบด้วย type ช่วยเอง
2. ระบุรูปแบบ `LiveFrame` และ `LatestSignal` ให้ชัด (ตอนนี้เป็น `object`) ที่ frontend สมมติไว้: `waveform` / `spectrum` เป็น `{x: number[], y: number[], z: number[]}` และแกนความถี่ของ spectrum ไล่จาก 0 ถึง `sample_rate_hz/2` เท่ากันทุก bin ถ้า sensor-signal ใช้รูปแบบอื่นแจ้งด้วย
3. ระบุคอลัมน์ของ CSV จาก `/anomaly/events/{id}/raw` และยืนยัน header `X-Time-Synced` (ค่า `true`/`false`) frontend อ่านค่านี้เพื่อเตือนผู้ใช้
4. ADR 0004: เมื่อตัดสินแล้ว แจ้ง frontend ว่าต้องส่ง CSRF header หรือไม่ ตอนนี้ frontend ส่งเฉพาะ cookie (`credentials: same-origin`) และไม่เก็บ token ที่ใดเลย
5. `/auth/login` ควรตอบ 401 สำหรับรหัสผ่านผิดและ 429 สำหรับ lockout (frontend แสดงข้อความต่างกัน) และ endpoint อื่นตอบ 401 เมื่อ session หมดอายุ (frontend จะกลับไปหน้า login)
6. API ต้องเสิร์ฟ `apps/web/dist` แบบ static และตั้ง path `/api/v1` ตามเดิม (frontend ใช้ hash routing จึงไม่ต้องมี rule fallback)

## frontend-web → infra-devops
1. เพิ่มขั้น build ของเว็บ (`cd apps/web && npm ci && npm run build`) ใน Dockerfile ของ API (multi-stage) หรือใน Makefile และให้ `make test` เรียก `npm test` ใน apps/web ตอนนี้ target `test` / `lint` ยังไม่ครอบ apps/web
2. ตรวจว่า `make check-secrets` ไม่ scan `apps/web/node_modules` และ `dist` (ควรข้ามโฟลเดอร์เหล่านี้)

## frontend-web → ผู้ใช้ (ต้องอนุมัติ)
1. ฟอนต์ไทยที่ bundle เอง: ตอนนี้ใช้ system font stack ล้วน ถ้าต้องการฟอนต์เดียวกันทุกเครื่อง ต้องอนุมัติเพิ่มไฟล์ฟอนต์ (เช่น Noto Sans Thai หรือ Sarabun สัญญาอนุญาต OFL) ไว้ใน apps/web/src/assets หรือ dependency `@fontsource/*`
2. @types/node ไม่ได้เพิ่ม: test หนึ่งไฟล์ใช้ type shim เล็ก ๆ ใน `src/test/node-shim.d.ts` แทน

## frontend-web → sensor-signal / ml-anomaly
1. ค่า sample rate ที่อนุญาตจริง: UI เสนอรายการชั่วคราว 100/200/500/1000 Hz (ต้องยืนยันบน Pi แล้วบันทึกใน docs/hardware-checklist.md)
2. สถิติ 4 ตัวของหน้าภาพรวม (RMS, ความถี่เด่น, Crest factor, Kurtosis) ใน contract ยังไม่บอกว่ารวมแกนหรือแยกแกน frontend แสดงเป็นค่าเดียว
