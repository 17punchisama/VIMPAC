# Requests ระหว่าง agent / ถึงผู้ใช้

รูปแบบ: ผู้ขอ -> ผู้รับ, เรื่อง, สถานะ

## sensor-signal -> ผู้ใช้ (ต้องตัดสินใจ; contracts/features.md ยังเป็นร่าง ไม่ได้แก้)
โค้ดใน `apps/api/app/analysis` ทำตามสัญญาตามที่เขียนไว้ทุกข้อ ส่วนที่สัญญาระบุ TBD หรือกำกวม ถูกทำเป็นพารามิเตอร์ที่ตั้งชื่อชัด
(`FeatureParams`, `WindowSpec`) เปลี่ยนค่าได้โดยไม่ต้องแก้โค้ด

| # | หัวข้อ | พารามิเตอร์ในโค้ด | ค่าเริ่มต้น | หมายเหตุ |
|---|---|---|---|---|
| 1 | ขนาดหน้าต่าง / overlap | `WindowSpec(size, overlap)` | ไม่มี (บังคับระบุ) | ข้อเสนอสัญญา: ยกกำลังสอง |
| 2 | จำนวนและขอบเขต band, หน่วยของ band_energy | `FeatureParams.band_edges_hz` | ไม่มี (บังคับระบุ) | band k = [edge_k, edge_k+1) Hz; จำนวน feature = 3 x (5 + band) ตอนนี้ `feature_order` สร้างจากพารามิเตอร์นี้ |
| 3 | kurtosis แบบ Pearson (ปกติ=3) หรือ excess (ปกติ=0) | `FeatureParams.kurtosis_definition` | ไม่มี (บังคับระบุ) | คำนวณแบบ population (ไม่ใช้ bias correction) |
| 4 | การปรับสเกลสเปกตรัม | `FeatureParams.spectrum_scaling` = `none` / `coherent_gain` | `none` (rfft ดิบหลังคูณ Hann) | `coherent_gain` = X / mean(window) ไม่มีตัวหาร N |
| 5 | Hann แบบ periodic หรือ symmetric | `FeatureParams.hann_symmetric` | `False` (periodic) | สัญญาเขียนแค่ "Hann" |
| 6 | crest_factor เมื่อ rms=0, kurtosis เมื่อความแปรปรวน=0, dominant_frequency เมื่อสเปกตรัมเป็นศูนย์ | `FeatureParams.degenerate_value` | `0.0` | ไม่ใช้ NaN เพราะจะทำให้โมเดลพัง |
| 7 | หน่วยของ band_energy | - | ผลรวม abs(X)^2 ตามสเกลที่เลือก (ไม่มีหน่วยฟิสิกส์ตรง ๆ) | ผูกกับข้อ 4 และขนาดหน้าต่าง: ค่าเปลี่ยนตาม N ถ้าไม่ normalize |
| 8 | sample rate และ DLPF_CFG จริง | `SensorConfig` | ไม่มีค่าเริ่มต้น | รับเฉพาะ rate = 1000/n (n จำนวนเต็ม) จนกว่าจะยืนยัน accelerometer output rate กับดาต้าชีต/ฮาร์ดแวร์; ถ้า DLPF bandwidth > Nyquist จะมี `alias_risk` และ warning (ยังไม่ปฏิเสธ config); `extract_features(..., sensor=...)` บังคับส่ง SensorConfig (หรือ None โดยชัดแจ้ง ซึ่งจะมี warning ว่าไม่ได้ประเมิน alias) เพื่อไม่ให้ลืม; UI ควรแสดง `FeatureVector.warnings`/`alias_risk` |
| 9 | (ตัดสินแล้วโดยผู้ใช้) FIFO overflow / I2C error | `Windower` | ออก window ปิด session ที่ `complete=0` (`unknown_loss=True`) แล้วเริ่ม session ใหม่ (window_index=0) | ตรงกับ `capture_sessions` / `UNIQUE(session_id, window_index)`; `Window.session_id` เป็น ordinal ต่อ Windower; `clock_provider(ordinal)` ถูกเรียกครั้งเดียวต่อ session ให้ backend สร้างแถว capture_sessions และ map ordinal -> id; `invalid_samples` -> `dropped_samples` (ในแถวปิด session ค่านี้คือ padding ไม่ใช่จำนวนที่หาย และอาจมีเฉพาะ sample ที่ซ้อนกับ window ก่อนหน้า); ค่า feature ของ window ที่ complete=0 อ่านได้เฉพาะ `diagnostic_values` และ backend ต้องตัดสินว่าจะเก็บ `features_json` ของแถวเหล่านี้อย่างไร (คอลัมน์ NOT NULL) เช่น `{}` |
| 10 | gap ที่ทราบจำนวนแต่ใหญ่มาก | `Windower(max_gap_fill_samples)` | 4 x ขนาดหน้าต่าง | เกินกว่านี้ถือเป็นการตัด session |

## sensor-signal -> infra-devops (Makefile)
`make test` รันเฉพาะ unittest ของ `tools/` ยังไม่รัน pytest ของ `apps/api/tests` ขอให้เพิ่ม `python -m pytest apps/api/tests -q`
(รันจาก repo root) ตอนนี้ต้องรัน pytest ตรง ๆ เอง

## Dependency (ผู้ใช้อนุมัติแล้ว 2026-11-28)
เพิ่ม `numpy>=1.24,<2` และ `smbus2>=0.4,<1` ท้าย `apps/api/requirements.txt` และ `pytest>=8,<10` ใน `apps/api/requirements-dev.txt`
(ไฟล์ใหม่ ยังไม่มี convention ใน repo; backend-api/infra ปรับได้ เช่นให้ Dockerfile ไม่ลง dev). scipy ไม่ได้รับอนุมัติและถูกเอาออกจากเทสต์แล้ว
numpy ทดสอบกับ 1.24.3 เท่านั้น (ช่วง <2 เป็นการเลือกอย่างระวังโดยไม่ได้ทดสอบเวอร์ชันอื่น)

## sensor-signal -> ผู้ใช้ (ขอบเขตโฟลเดอร์)
เทสต์อยู่ที่ `apps/api/tests/sensor_signal/` (โฟลเดอร์ใหม่ ไม่ทับไฟล์ของ backend-api) ซึ่งอยู่นอกรายชื่อโฟลเดอร์ที่ CLAUDE.md ให้
sensor-signal (`tests/fixtures`) ขอให้ยืนยันหรือย้ายตามที่ต้องการ
