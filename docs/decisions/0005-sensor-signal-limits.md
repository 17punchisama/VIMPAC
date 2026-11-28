# 0005 ข้อจำกัดของ MPU6050 และการออกแบบ pipeline สัญญาณ

สถานะ: เสนอ (โดย sensor-signal) | ค่าทั้งหมดของ MPU6050 ในเอกสารนี้ **ยังไม่ได้ตรวจกับดาต้าชีตจริงและยังไม่ได้วัดบนฮาร์ดแวร์**
(ไม่มีดาต้าชีตใน repo ค่ามาจากความจำของผู้เขียน)

## บริบท
ฮาร์ดแวร์ final คือ Pi 5 + MPU6050 ผ่าน I2C ไม่มี RTC ต้องการ feature จากการสั่นที่ deterministic และไม่ให้ผลเกินจริง

## ข้อจำกัดของระบบที่บันทึกไว้ (`app/sensor/limits.py`, ทุกรายการ verified=False)
| รายการ | ค่า | สถานะ |
|---|---|---|
| Accelerometer output rate สูงสุด | ราว 1 kHz | ยังไม่ตรวจดาต้าชีต |
| Bandwidth (-3 dB) ตาม DLPF_CFG 0..6 | 260, 184, 94, 44, 21, 10, 5 Hz | ยังไม่ตรวจดาต้าชีต |
| Base rate ของ SMPLRT_DIV | 8 kHz เมื่อ DLPF_CFG=0, 1 kHz เมื่อ 1..6 | ยังไม่ตรวจดาต้าชีต |
| FIFO | 1024 byte; accel อย่างเดียว 6 byte/sample (170 sample) | ยังไม่ตรวจดาต้าชีต |

ผลต่อการออกแบบ
- `SensorConfig` ปฏิเสธ sample rate > 1000 Hz (accelerometer ไม่ได้ผลิตข้อมูลใหม่เร็วกว่านั้น) และ rate ที่ SMPLRT_DIV ทำให้ได้ไม่ตรงเป๊ะ
- ความถี่ที่เชื่อถือได้ = min(sample_rate/2, bandwidth ตาม DLPF_CFG) (`usable_max_frequency_hz`)
- ไม่มีการชดเชย: ไม่ extrapolate ไม่ปรับ gain เหนือ bandwidth ไม่ interpolate sample ที่หาย `extract_features(..., reliable_max_hz=)` ทำได้อย่างเดียวคือใส่ warning ค่า feature ไม่เปลี่ยน
- ถ้า sample rate จริงบน Pi ต่ำกว่าที่ตั้ง (ต้องวัด) ความถี่เด่นและ band จะผิดสัดส่วน ดู hardware-checklist

## การตัดสินใจ
1. เวลา = index / sample rate เท่านั้น ห้ามอ่านนาฬิการะบบใน `app/sensor` และ `app/analysis` (มีเทสต์ตรวจ) เวลา absolute ได้ก็ต่อเมื่อผู้เรียกส่ง `SessionClock(time_synced=True, epoch_utc_s=...)` มิฉะนั้นเป็น None และ `time_synced=False`
   นาฬิกา monotonic ของ host ใช้ได้เฉพาะวัด rate/jitter (diagnostic)
2. sample ที่ทราบว่าหาย (replay/mock) ไม่ถูกเติมค่า: หน้าต่างที่ครอบคลุมถูก flag `complete=False` และ `to_model_input()` ปฏิเสธ
3. FIFO overflow หรือ I2C error: จำนวนที่หายไม่ทราบและ byte stream อาจเหลื่อม reader จึง reset FIFO ทิ้งข้อมูลรอบนั้น แล้วรายงาน `unknown_loss_before` Windower เริ่ม capture session ใหม่ (ตรงกับ `capture_sessions` ใน contracts/features.md)
4. ค่า TBD ในสัญญา (band, kurtosis, scaling, ขนาด/overlap) เป็นพารามิเตอร์ที่ตั้งชื่อชัด ดู docs/requests.md ไม่แก้สัญญา
5. Reader เขียนเทียบ interface `I2CBus` (ลายเซ็นเดียวกับ smbus2) ทดสอบด้วย fake bus เท่านั้น พฤติกรรมของ register จริงยังไม่ได้ทดสอบ
6. Fixture ทั้งหมดเป็น synthetic และติดป้ายใน `meta_json` ไม่ใช่การบันทึกจาก MPU6050

## ทางเลือกที่ไม่เลือก
- เติม (interpolate) sample ที่หาย: ทำให้สเปกตรัมดูสมบูรณ์เกินจริง
- ใช้เวลาระบบเป็นเวลา sample: jitter ของ Linux ทำให้ FFT เพี้ยน และ Pi ไม่มี RTC
