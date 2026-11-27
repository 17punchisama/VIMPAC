# 0001 — ขอบเขต MVP

สถานะ: ยอมรับ · อ้างอิง: docs/architecture/mvp.md §1

## บริบท
โปรเจกต์จบมหาวิทยาลัย ฮาร์ดแวร์ final (Pi 5 + MPU6050, Wi-Fi อย่างเดียว) เวลาจำกัด baseline เดิมมีส่วนประกอบแบบ product ที่เกินความจำเป็น

## สิ่งที่ตัดออกจาก baseline เดิม
| ส่วน | สถานะใน MVP | เหตุผล |
|---|---|---|
| Central Registry + username reservation | ตัด | ใช้ชื่อโดเมนที่ผู้พัฒนากำหนดล่วงหน้า provision ครั้งเดียวด้วย script |
| Superadmin ฝั่ง central | ตัด | ผู้ใช้หลายคนในเครื่องเดียว role เดียวกัน |
| provisioning-agent บน Pi | ตัด | ใช้ tools/provision-device.py บนเครื่องผู้พัฒนา ทำให้ API token ไม่อยู่บน Pi |
| ai-inference เป็น HTTP service | รวม | ฝัง ONNX Runtime ใน process เดียวกับ API |
| network-manager / recovery เป็น container | ย้ายไป host | ใช้ nmcli + systemd บน host เพราะห้าม privileged container; hotspot เป็น stretch goal |
| Next.js SSR | เปลี่ยนเป็น static | ไม่ต้องมี Node ตอนรันบน Pi |

## ทางเลือกที่ยังไม่ตัดสินใจ
- ชั้นรวมข้อมูลสำหรับหน้ารวมหลายอุปกรณ์ (hub Pi หรือเซิร์ฟเวอร์กลาง): MVP ไม่มี central server จึงยังไม่มี endpoint รวมใน contracts/openapi.yaml

## ผลที่ตามมา
- ระบบเป็น per-device; หน้ารวมอุปกรณ์ตาม wireframe ยังทำจริงไม่ได้จนกว่าจะตัดสินใจเรื่องชั้นรวมข้อมูล
- ทุกอย่างที่ตัดออกอยู่ใน Future Work (mvp.md §10)
