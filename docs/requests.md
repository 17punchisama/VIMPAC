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
| 8 | sample rate และ DLPF_CFG จริง | `SensorConfig` | sample rate/DLPF ไม่มีค่าเริ่มต้น | ต้องยืนยันบน Pi (hardware-checklist) |
| 9 | พฤติกรรมเมื่อเกิด FIFO overflow / I2C error | `Windower` | เริ่ม capture session ใหม่ (window_index=0) ทิ้ง buffer เดิม | จำนวน sample ที่หายไม่ทราบ จึงรักษาเวลา index ต่อเนื่องไม่ได้ ตรงกับ `capture_sessions` ในสัญญา ขอยืนยันว่าต้องการแบบนี้ |
| 10 | gap ที่ทราบจำนวนแต่ใหญ่มาก | `Windower(max_gap_fill_samples)` | 4 x ขนาดหน้าต่าง | เกินกว่านี้ถือเป็นการตัด session |

## sensor-signal -> infra-devops (Makefile)
`make test` รันเฉพาะ unittest ของ `tools/` ยังไม่รัน pytest ของ `apps/api/tests` ขอให้เพิ่ม `python -m pytest apps/api/tests -q`
(รันจาก repo root) ตอนนี้ต้องรัน pytest ตรง ๆ เอง

## sensor-signal -> backend-api / ผู้ใช้ (dependency; ต้องถามผู้ใช้ก่อนเพิ่ม)
ไม่ได้แก้ `apps/api/requirements.txt` (เป็นของ backend-api และห้ามเพิ่ม dependency โดยไม่ถาม)
- `numpy` — โค้ด analysis/sensor ต้องใช้ (rfft, array) ขอเพิ่มและ pin เวอร์ชัน (ทดสอบกับ 1.24.3 บนเครื่องพัฒนา; Python 3.11)
  หมายเหตุ: mvp.md ไม่ได้ระบุ numpy ตรง ๆ จึงขอยืนยัน
- `pytest` — ใช้รันเทสต์ (dev dependency) ทดสอบกับ 9.2.0
- `scipy` — ไม่จำเป็นต่อโค้ด ใช้เฉพาะตรวจเทียบ Hann ใน test_features.py (`scipy.signal.get_window`) ถ้าไม่ต้องการ dependency นี้ ให้ลบ cross-check นั้น
- `smbus2` — ต้องใช้กับ `open_smbus2_bus()` เพื่ออ่าน I2C จริงบน Pi (import แบบ lazy; ตัว reader เองไม่ต้องใช้)

## sensor-signal -> ผู้ใช้ (ขอบเขตโฟลเดอร์)
เทสต์อยู่ที่ `apps/api/tests/sensor_signal/` (โฟลเดอร์ใหม่ ไม่ทับไฟล์ของ backend-api) ซึ่งอยู่นอกรายชื่อโฟลเดอร์ที่ CLAUDE.md ให้
sensor-signal (`tests/fixtures`) ขอให้ยืนยันหรือย้ายตามที่ต้องการ
