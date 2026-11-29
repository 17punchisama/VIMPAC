# 0006 — เฟรมเวิร์ก frontend: Vite + React + TypeScript (static build)

สถานะ: ยอมรับ (ผู้ใช้ตัดสินใจ) · ผู้เขียน: frontend-web · หมายเหตุ: เลข 0005 ถูกใช้ไปแล้วบน branch อื่น จึงเริ่มที่ 0006

## บริบท
docs/architecture/mvp.md บังคับให้ Dashboard build เป็นไฟล์ static ให้ API เสิร์ฟ ไม่มี Node รันบน Pi และต้องใช้งานได้เมื่อไม่มีอินเทอร์เน็ต
Backend ยังไม่พร้อม ต้องพัฒนาหน้าจอกับ mock ที่ตรงกับ contracts/openapi.yaml ไปก่อน

## ทางเลือก
1. Vite + React + TypeScript (เลือก): ระบบนิเวศใหญ่ หาตัวอย่างและคนช่วยได้ง่ายสำหรับโปรเจกต์จบ มี type ร่วมกับ type ที่ generate จาก OpenAPI ได้ตรง ๆ
2. Vite + Svelte (หรือ SvelteKit แบบ static adapter): bundle เล็กกว่าและโค้ดสั้นกว่า แต่ระบบนิเวศเล็กกว่า และ test กับ type ของ OpenAPI ต้องตั้งค่าเพิ่ม

## การตัดสินใจ
- ใช้ Vite + React 19 + TypeScript ผลลัพธ์คือโฟลเดอร์ `apps/web/dist` (HTML/JS/CSS) ให้ API เสิร์ฟ ไม่มี server-side rendering
- dev dependency ที่อนุมัติ: Vite, typescript, vitest, @testing-library/*, jsdom, openapi-typescript (รวม @types/react, @types/react-dom ซึ่งเป็น type ของ React)
  - TypeScript ล็อกที่ 5.9 เพราะ openapi-typescript ยังใช้ API ของ TypeScript 5 (ทดลองกับ 7.0 แล้วรันไม่ได้)
  - ไม่ใช้ plugin React ของ Vite และไม่ใช้ router/state library: JSX ใช้ automatic runtime จาก tsconfig, routing เป็น hash (`#/m/<id>/<tab>`) เขียนเองเล็ก ๆ เพราะ API เสิร์ฟ static ไม่ต้องมี rule fallback
- กราฟเป็น SVG เขียนเอง ไม่ใช้ chart library แยกซีรีส์ด้วยลายเส้น (ทึบ/ประ/จุด) ไม่ใช่สีอย่างเดียว
- ไม่ใช้ msw: mock อยู่ใน repo (`src/api/mock`) ให้รูปแบบ response ตาม openapi.yaml สลับด้วย `VITE_API_MODE=mock|real`
  - `npm run dev` = mock, `npm run dev:real` = proxy ไป API จริง, `npm run build` = real และ bundle ไม่มีโค้ด mock (ตรวจแล้วว่าไม่มีรหัสผ่านตัวอย่างอยู่ใน dist)
- type ของ API มาจาก `npm run gen:api` (openapi-typescript อ่าน contracts/openapi.yaml) ส่วน client เป็น fetch wrapper เขียนเองให้ตรง type นั้น
- Font: ใช้ system font stack ล้วน ไม่โหลดจาก CDN (ตัวอักษรไทยมาจากระบบปฏิบัติการ) ถ้าต้องการฟอนต์ไทยที่หน้าตาเหมือนกันทุกเครื่องต้องขออนุมัติเพิ่มไฟล์ฟอนต์ที่ bundle เอง (ดู docs/requests.md)
- Auth: สมมติว่า session เป็น cookie httpOnly ที่ API ตั้งให้ (ADR 0004 ยังไม่ตัดสิน) โค้ด frontend ไม่อ่านและไม่เก็บ token ใน localStorage/sessionStorage และไม่ส่ง CSRF header ใด ๆ จนกว่า ADR 0004 จะตัดสิน
- สถานะ offline เป็นของฝั่ง client: คำขอที่ล้มเหลวระดับเครือข่ายทำให้แสดงแบนเนอร์ออฟไลน์พร้อมเวลาที่ได้ข้อมูลล่าสุด ส่วน `no_data` คือเครื่องที่ไม่ได้ติดเซ็นเซอร์ (ADR 0002)

## ผลที่ตามมา
- ต้องเพิ่มขั้น build (`npm ci && npm run build` ใน apps/web) และการคัดลอก `dist/` เข้า image ของ API ซึ่งเป็นงานของ infra-devops / backend-api (บันทึกใน docs/requests.md)
- ถ้า ADR 0004 เลือกใช้ CSRF token ต้องเพิ่ม header ใน `src/api/real.ts`
- รูปแบบ waveform/spectrum ของ `/live` และ `/sensors/latest` ใน contract ยังเป็น `object` frontend สมมติเป็น x/y/z array และ frequency 0..sample_rate/2 ต้องยืนยันกับ sensor-signal
