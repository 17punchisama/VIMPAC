# Feature Contract (STUB)

สถานะ: **stub** — ค่าที่ต้องอ่านจาก `prototype/` ยังเป็น TBD เพราะ `prototype/` ยังไม่อยู่ใน repo
(ผู้ใช้ยืนยันว่าไม่มี prototype ณ ตอน bootstrap) การเปลี่ยนสัญญานี้ต้องถามผู้ใช้ก่อน (ดู CLAUDE.md)

ที่มาของค่า: อ้างอิง docs/architecture/mvp.md §4 สำหรับขั้นตอนและรายชื่อ feature; ค่าตัวเลขจริงยังไม่มีที่มา

## ขั้นตอนประมวลผล (จาก mvp.md §4)
แบ่งหน้าต่างขนาดคงที่ → ตัด DC → window function (Hann) → FFT → สกัด feature ต่อแกน

| พารามิเตอร์ | ค่า | ที่มา |
|---|---|---|
| ขนาดหน้าต่าง (samples) | TBD | prototype/ (ไม่มี) |
| overlap | TBD | prototype/ (ไม่มี) |
| sample rate | TBD (ตั้งค่าได้, ยืนยันบน Pi) | docs/hardware-checklist.md |
| การตัด DC | ลบค่าเฉลี่ยของหน้าต่าง (ยืนยันกับ prototype) | mvp.md §4 |
| window function | Hann | mvp.md §4 |
| ช่วงวัด | ±2/4/8/16 g ตั้งค่าได้ | mvp.md §4 |

## Feature ต่อแกน (แกน x, y, z)
| ชื่อ | หน่วย | นิยาม |
|---|---|---|
| rms | g | TBD (ยืนยันกับ prototype) |
| peak | g | TBD |
| crest_factor | ไม่มีหน่วย | peak / rms |
| kurtosis | ไม่มีหน่วย | TBD (excess หรือ Pearson ต้องระบุ) |
| dominant_frequency | Hz | TBD |
| band_energy | TBD | TBD: จำนวนและขอบเขตของ band |

## ลำดับ feature (feature_order)
TBD — ต้องตรงกับ `feature_order[]` ใน manifest.json ของโมเดล (ml/manifest.schema.json)
ตัวอย่างรูปแบบชื่อ: `<axis>_<feature>` เช่น `x_rms` (ยังไม่ยืนยัน)

## ข้อจำกัด
MPU6050 bandwidth ราว 260 Hz: ความถี่เด่นและ band energy เหนือช่วงนี้ไม่น่าเชื่อถือ
