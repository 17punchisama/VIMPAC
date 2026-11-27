# Feature Contract

สถานะ: **ร่าง (draft)** รอผู้ใช้ยืนยัน — การเปลี่ยนสัญญานี้ต้องถามผู้ใช้ก่อน (ดู CLAUDE.md)
เจ้าของร่วม: ml-anomaly + sensor-signal

ที่มาของค่า: ขั้นตอนและรายชื่อ feature มาจาก docs/architecture/mvp.md §4 ส่วนนิยามสูตรด้านล่างเป็น **ข้อเสนอมาตรฐาน**
เพราะ `prototype/` ไม่อยู่ใน repo (ผู้ใช้ยืนยันว่าไม่มี) จึงยังไม่มีค่าจริงจากต้นแบบ ทุกค่าที่ระบุ TBD ต้องกำหนดก่อนเขียนโค้ด analysis

## ขั้นตอนประมวลผล (mvp.md §4)
1. แบ่งหน้าต่างขนาดคงที่ต่อแกน (x, y, z) จาก SampleSource
2. ตัด DC: ลบค่าเฉลี่ยของหน้าต่าง (ต่อแกน)
3. คูณ window function: Hann
4. FFT (rfft) → สเปกตรัมด้านเดียว
5. สกัด feature ต่อแกน
- เวลาของหน้าต่าง = `window_index × (window_size − overlap) ÷ sample_rate` นับจากต้น capture session (ไม่ใช้เวลาระบบ)
- capture session ใหม่เริ่มเมื่อ reader รีสตาร์ท, ย้าย/activate เซ็นเซอร์ หรือเปลี่ยน sample rate/ช่วงวัด (`capture_sessions` ใน db-schema.sql) `window_index` นับใหม่ทุก session
- หน้าต่างที่ไม่สมบูรณ์ (FIFO overflow / sample หลุด) ต้อง flag `complete = 0` และห้ามส่งเข้าโมเดลหรือ baseline

## พารามิเตอร์
| พารามิเตอร์ | ค่า | สถานะ |
|---|---|---|
| ขนาดหน้าต่าง (samples) | TBD (ข้อเสนอ: ยกกำลังสอง) | รอ prototype/ หรือผู้ใช้ |
| overlap | TBD | รอผู้ใช้ |
| sample rate | TBD ตั้งค่าได้; ความถี่สูงสุดที่ตรวจได้ = sample_rate ÷ 2 | ยืนยันบน Pi (docs/hardware-checklist.md) |
| ช่วงวัด | ±2/4/8/16 g ตั้งค่าได้ | mvp.md §4 |
| DC removal | ลบ mean ของหน้าต่าง | ข้อเสนอ |
| rms/peak/crest/kurtosis | คำนวณจากสัญญาณ time-domain หลังตัด DC **ก่อน**คูณ Hann (ไม่ให้ window บิดค่า) | ข้อเสนอ รอยืนยัน |
| dominant_frequency/band_energy | คำนวณจากสเปกตรัมหลังคูณ Hann | ข้อเสนอ รอยืนยัน |
| window function | Hann | mvp.md §4 |
| การปรับสเกลสเปกตรัม | TBD (เช่น แก้ coherent gain ของ Hann) | รอผู้ใช้ |
| หน่วยของค่าเร่ง | g (แปลงจาก LSB ตามช่วงวัด) | ข้อเสนอ |

## Feature ต่อแกน (แกน x, y, z)
| ชื่อ | หน่วย | นิยาม (ข้อเสนอ) |
|---|---|---|
| rms | g | sqrt(mean(x²)) หลังตัด DC |
| peak | g | max(abs(x)) หลังตัด DC |
| crest_factor | ไม่มีหน่วย | peak ÷ rms (rms = 0 → TBD นิยามกรณีขอบ) |
| kurtosis | ไม่มีหน่วย | TBD: Pearson (ปกติ = 3) หรือ excess (ปกติ = 0) |
| dominant_frequency | Hz | ความถี่ของ bin ที่มีขนาดสูงสุด ไม่รวม bin DC |
| band_energy_<k> | TBD | ผลรวม \|X\|² ใน band k; จำนวนและขอบเขต band = TBD |

ข้อจำกัด: MPU6050 bandwidth ราว 260 Hz (ตรวจกับดาต้าชีต) band และความถี่เด่นเหนือช่วงนี้ไม่น่าเชื่อถือ ห้ามชดเชยเกินจริง

## ลำดับ feature (`feature_order`)
ชื่อรูปแบบ `<axis>_<feature>` เรียงแกนก่อน (x, y, z) แล้วเรียง feature ตามตารางข้างบน:
`x_rms, x_peak, x_crest_factor, x_kurtosis, x_dominant_frequency, x_band_energy_0 … , y_rms, …, z_…`
- จำนวนทั้งหมด = 3 × (5 + จำนวน band) — **TBD จนกว่าจะกำหนด band**
- ต้องตรงกับ `feature_order[]` ใน manifest.json (ml/manifest.schema.json) และคอลัมน์/คีย์ใน `feature_windows.features_json`
- เปลี่ยนลำดับหรือชื่อ = เปลี่ยนสัญญา ต้องถามผู้ใช้และ bump version โมเดล

## ที่หน้าจอใช้
Overview แสดง 4 ค่า: RMS, ความถี่เด่น, Crest factor, Kurtosis — **TBD** ว่าแสดงรวมแกนอย่างไร (เช่น สูงสุดของสามแกน หรือเลือกแกน)
