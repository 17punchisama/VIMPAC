# Hardware checklist (ต้องยืนยันบน Pi จริง — ห้ามเดา)

ที่มา: docs/architecture/mvp.md §11 ค่าที่ยังไม่ยืนยันทั้งหมดเป็น TBD

| รายการ | ค่า | ยืนยันแล้ว |
|---|---|---|
| Raspberry Pi OS รุ่นและ version | TBD | [ ] |
| RAM และสื่อบันทึก (SD/SSD) | TBD | [ ] |
| I2C address ของ MPU6050 (`i2cdetect -y 1`) | TBD | [ ] |
| Device path (`/dev/i2c-1`) | TBD (docker-compose ใส่ไว้ชั่วคราว) | [ ] |
| sample rate และ jitter จริงผ่าน FIFO | TBD | [ ] |
| การใช้ RAM/CPU ขณะรัน | TBD | [ ] |
| Wi-Fi จัดการด้วย NetworkManager หรือระบบอื่น | TBD | [ ] |
| ชนิด Wi-Fi ของโรงงาน (WPA2-Personal/Enterprise/captive portal) | TBD | [ ] |
| Cloudflare Tunnel ออกจากเครือข่ายโรงงานได้หรือไม่ | TBD | [ ] |
| วิธีสร้างความผิดปกติจำลองที่ปลอดภัย | TBD | [ ] |
| โดเมน vimpac.site และ API token (เครื่องพัฒนาเท่านั้น) | TBD | [ ] |
| วิธีคืนค่า hotspot/เข้าถึงเครื่องเมื่อ Wi-Fi เชื่อมไม่ได้ | TBD | [ ] |

## เพิ่มจาก infra (3.6) — ต้องทดสอบบน Pi จริง
| รายการ | ค่า | ยืนยันแล้ว |
|---|---|---|
| Image ARM64 build และรันบน Pi 5 ได้ (`make build-arm64`) | ยังไม่ได้ทดสอบ | [ ] |
| gid ของกลุ่ม i2c บน host (สำหรับ `group_add` ใน compose) | TBD | [ ] |
| container uid/gid 10001 เขียน volume `/data` และอ่าน `/dev/i2c-1` ได้ | TBD | [ ] |
| NetworkManager ใช้ interface ชื่ออะไร (handler ใช้ `wlan0`) | TBD | [ ] |
| `nmcli --ask` อ่านรหัสผ่านจาก stdin ได้ในเวอร์ชันบน Pi | TBD | [ ] |
| socket `/run/vimpac/wifi.sock` เข้าถึงได้จาก container (สิทธิ์กลุ่ม vimpac) | TBD | [ ] |
| `read_only: true` + tmpfs `/tmp` ไม่ทำให้แอปพัง | TBD | [ ] |
| การเปิดพอร์ต 8000 สู่ LAN (compose `ports`) ตามที่ผู้ใช้ต้องการ | TBD (ผู้ใช้ตัดสิน) | [ ] |
| `provision-device.py --apply` กับ Cloudflare API จริง (endpoint ถูกต้อง) | ยังไม่เคยรัน | [ ] |
| `/run/vimpac` เป็น `root:vimpac 0750` หลัง boot (`ls -ld /run/vimpac`, ผ่าน `vimpac-tmpfiles.conf`) และ uid 10001 เชื่อม socket ได้ | ยังไม่ได้ทดสอบ | [ ] |
| compose `ports` ผูก `127.0.0.1:8000` แล้ว (เข้า LAN ไม่ได้โดยตั้งใจ) ถ้าต้องการ LAN ให้ผู้ใช้ตัดสินหลัง ADR 0004 | ผูก loopback แล้ว | [ ] |
| `cloudflare/cloudflared:2026.11.2` มี image arm64 และรันบน Pi 5 ได้ (ตรวจ manifest แล้ว ยังไม่ได้รัน) | ยังไม่ได้ทดสอบบน Pi | [ ] |
| `docker buildx build --platform linux/arm64 apps/api` สำเร็จบน Docker Desktop (QEMU) | สำเร็จ 2026-11-28 (ยังไม่ได้รัน container arm64) | [ ] |
| Quick tunnel (`make quick-tunnel-up`): cloudflared พิมพ์ URL `https://<words>.trycloudflare.com` ในรูปแบบที่ `scripts/quick-tunnel.sh` อ่านได้, `read_only: true` ใช้ได้, WebSocket/live view ผ่าน quick tunnel ได้หรือไม่, ชื่อตัวแปร `VIMPAC_ALLOWED_ORIGINS` ตรงกับโค้ดแอป | ยังไม่ได้ทดสอบ (ยังไม่เคยติดต่อ Cloudflare) | [ ] |

## เพิ่มจาก sensor-signal — ต้องยืนยันบน Pi จริง (โค้ดผ่านเฉพาะ fake bus ไม่ใช่ฮาร์ดแวร์)
| รายการ | ค่า | ยืนยันแล้ว |
|---|---|---|
| I2C address จริง (0x68 หรือ 0x69 ตามขา AD0) — `SensorConfig.i2c_address` ไม่มีค่าเริ่มต้น | TBD | [ ] |
| WHO_AM_I ที่ตัวจริงตอบ (โค้ดคาด 0x68; clone อาจตอบอื่น ตั้ง `expected_who_am_i=None` เพื่อปิดเช็ก) | TBD | [ ] |
| Device path / bus number (`/dev/i2c-1` ตรงกับ `SensorConfig.i2c_bus=1`) | TBD | [ ] |
| ตารางรีจิสเตอร์ใน `app/sensor/mpu6050.py` (0x19, 0x1A, 0x1C, 0x23, 0x38, 0x3A, 0x6A, 0x6B, 0x72, 0x74, 0x75 และ bit ของ FIFO_EN/USER_CTRL/INT_STATUS) ตรงกับดาต้าชีต | จากความจำ ยังไม่ได้เทียบ | [ ] |
| ลำดับ reset FIFO (FIFO_EN=0 -> USER_CTRL reset -> USER_CTRL FIFO_EN -> FIFO_EN accel) ใช้ได้จริงและ FIFO ไม่เหลื่อมหลัง reset | ยังไม่ได้ทดสอบ | [ ] |
| บิต FIFO_OFLOW ใน INT_STATUS ถูกตั้งแม้ INT_ENABLE=0 และถูกเคลียร์เมื่ออ่าน | สมมติจากความจำ ยังไม่ได้ทดสอบ | [ ] |
| Sample rate จริงที่ตั้งผ่าน SMPLRT_DIV (ตรง `SensorConfig.sample_rate_hz` ไหม) วัดด้วย `QualityTracker`/`estimate_rate` นานพอ (ppm) | TBD | [ ] |
| Jitter จริง (ค่าที่ `estimate_rate` ให้เป็นขอบบน เพราะเวลามาจากการอ่านเป็นก้อน) | TBD | [ ] |
| Sample rate สูงสุดที่ I2C (400 kHz?) อ่าน FIFO ทันโดยไม่ overflow พร้อม CPU/RAM ที่ใช้ | TBD | [ ] |
| ความถี่ polling ที่เหมาะสม (FIFO เต็มใน 170 sample = 170 ms ที่ 1 kHz) และ SMBus block read จำกัด 32 byte ทำงานกับ driver จริง (`fifo_chunk_bytes`=30) | TBD | [ ] |
| Sample ที่หายโดยไม่ overflow/ไม่มี OSError (เช่น host ช้า) ตรวจจับไม่ได้ในโค้ด ต้องดูผ่านอัตรา sample ที่ประเมินจากเวลา | ต้องออกแบบการทดสอบ | [ ] |
| Bandwidth จริงของ accelerometer ที่ DLPF_CFG ที่เลือก (260 Hz ที่ DLPF_CFG=0 จากความจำ) และความราบของ response | TBD | [ ] |
| Accelerometer output rate สูงสุด ~1 kHz ตามดาต้าชีต | จากความจำ ยังไม่ได้ตรวจ | [ ] |
| ความไม่แน่นอนของ offset/scale ของ accelerometer (ไม่มีการ calibrate ในโค้ด; feature ตัด DC แต่ scale ผิดมีผลกับ rms/peak) | TBD | [ ] |
| `smbus2` ติดตั้งใน image และ `open_smbus2_bus` ทำงานบน Pi (ยังไม่เคยรัน) | ยังไม่ได้ทดสอบ | [ ] |
| การใช้ RAM/CPU ของ pipeline (window x FFT) ที่ขนาดหน้าต่างและ rate จริง | TBD | [ ] |
| Fixture เป็น synthetic ทั้งหมด ต้องบันทึกข้อมูลจริงจาก MPU6050 (ทั้งเครื่องปกติและจำลองผิดปกติ) มาแทนก่อนใช้ประเมินโมเดล | ยังไม่มี | [ ] |
| Accelerometer output rate เป็น 1 kHz เสมอ (แม้ gyro base 8 kHz เมื่อ DLPF_CFG=0)? โค้ดรับเฉพาะ sample rate = 1000/n จนกว่าจะยืนยัน; ถ้ายืนยันว่า rate อื่นได้ ต้องแก้ `SensorConfig` | รอดาต้าชีต/วัดจริง | [ ] |
| ค่า `rate_tolerance_ppm` ของ `QualityTracker` (เกณฑ์ `rate_suspect` สำหรับ sample หายแบบเงียบ) ต้องกำหนดจากความแม่นของ clock จริงและ jitter ของ host; software พิสูจน์ silent loss ไม่ได้ | TBD | [ ] |
| DLPF_CFG ที่เลือกให้ bandwidth < sample_rate/2 (เลี่ยง alias); ถ้าไม่ใช่ `alias_risk=True` และ feature จะมี warning | ต้องเลือกค่า config | [ ] |
| Index 0 ของ session คือ sample แรกหลังเปิด FIFO ห่างจาก epoch ที่ใช้ sync ได้ไม่เกินช่วง polling (สำคัญถ้าต้องการเวลา absolute ละเอียด) | ยังไม่ได้วัด | [ ] |
| หลัง session แตกจาก gap ใหญ่หรือ overflow เวลา absolute ของ session ใหม่ต้องมี epoch ใหม่จากการ sync (ไม่ต่อเนื่องกับ session ก่อน) | ต้องออกแบบฝั่ง backend | [ ] |

## เพิ่มจาก backend-api — argon2id, rate limit และ SQLite บน Pi 5 (ยังไม่เคยวัดบน Pi; ค่าในโค้ดมาจากค่าเริ่มต้นของ library)
พารามิเตอร์ปัจจุบัน (pin ใน `app/core/security.py`): argon2id time_cost 3, memory 64 MiB, parallelism 4; hash/verify พร้อมกันได้ 2 (`VIMPAC_HASH_CONCURRENCY`) รอคิวสูงสุด 3 วินาที (`VIMPAC_HASH_WAIT_SECONDS`) แล้วตอบ 429 ห้ามลดพารามิเตอร์โดยไม่มีผลวัดในตารางนี้
| รายการ | ค่า | ยืนยันแล้ว |
|---|---|---|
| เวลา 1 ครั้งของ `hash_password` และ `verify_password` ที่พารามิเตอร์ข้างต้น (มัธยฐานและ p95 ของ 20 ครั้ง ขณะ idle, ใน container จริง) | TBD (ตั้งเป้าให้ login ไม่เกิน ~1 วินาที ถ้าเกินให้พิจารณาปรับ parallelism/time_cost โดยบันทึกเหตุผลใน ADR) | [ ] |
| RAM สูงสุด (peak RSS ของ container) ระหว่าง hash 1 ครั้ง เทียบกับ idle | TBD (คาดว่าเพิ่มราว 64 MiB ต่อ 1 ครั้ง จากพารามิเตอร์ ยังไม่ได้วัด) | [ ] |
| Login พร้อมกัน 2, 5, 20 คำขอ (ผ่านหลาย /64 หรือปิด rate limit ชั่วคราว): เวลาตอบ p95, peak RSS, สัดส่วนที่ได้ 429 จากเพดาน (`rate_limited` หลังรอ 3 วินาที), และ sensor writer/live ยังทัน sample rate ไหม | TBD | [ ] |
| ค่า `VIMPAC_HASH_CONCURRENCY` ที่เหมาะบน Pi 5 (1 หรือ 2) ตามผลข้างบน และ RAM ว่างของ container (`mem_limit` ใน compose) พอสำหรับ concurrency x 64 MiB + app | TBD | [ ] |
| `argon2-cffi` มี wheel สำหรับ linux/aarch64 และ import ได้ใน image arm64 (ไม่ต้อง compile) | ยังไม่ได้ทดสอบ | [ ] |
| Rate limiter: เวลาต่อคำขอของ `RateLimiter.allow` ที่ 10,000 key บน Pi (เครื่องพัฒนา Windows: 40,000 key ใช้ 0.12 วินาที) และ RAM ที่ 10,000 key | TBD | [ ] |
| ที่อยู่ peer จริงของ app เมื่อ cloudflared อยู่ใน bridge network (ต้องอยู่ใน `VIMPAC_TRUSTED_PROXIES`) และ `CF-Connecting-IP` จาก Cloudflare เป็น IPv6 จริงหรือไม่ (ใช้กลุ่ม /64) | ยังไม่ได้ทดสอบ | [ ] |
| ขนาดไฟล์ SQLite และเวลาของ retention job เมื่อ audit_log เต็มเพดาน (100,000 แถว) และ `loginfail:` 5,000 แถว บนการ์ด SD จริง (รวม WAL checkpoint) | TBD | [ ] |

## เพิ่มจากโหมด LAN/hotspot และการเก็บข้อมูลฝึก (2026-12-01) — ยังไม่ได้ทดสอบบน Pi จริง
| รายการ | ค่า | ยืนยันแล้ว |
|---|---|---|
| `sudo bash infrastructure/host/setup-pi.sh` รันผ่านบน Pi จริง (keyfile `VIMPAC-Hotspot` ถูกโหลดโดย NetworkManager) | ยังไม่ได้ทดสอบ | [ ] |
| Pi บูตโดยไม่มี Wi-Fi ที่จำไว้ แล้วปล่อย hotspot เอง (priority -10) และเมื่อเจอ Wi-Fi ที่จำไว้ต่อกลับได้ | ยังไม่ได้ทดสอบ | [ ] |
| `http://vimpac.local` เปิดได้บน iOS, Android (Chrome), Windows ทั้งบน Wi-Fi ปกติและบน hotspot | ยังไม่ได้ทดสอบ | [ ] |
| `address=/vimpac.local/10.42.0.1` ใน `/etc/NetworkManager/dnsmasq-shared.d/` ถูกใช้โดย NM บน Pi | ยังไม่ได้ทดสอบ | [ ] |
| `make lan-config` ผ่าน (Compose >= 2.24.4, tag `!override`) และพอร์ต 80 ว่าง | ยังไม่ได้ทดสอบ (เครื่องพัฒนาไม่มี Docker) | [ ] |
| container uid 10001 + `group_add: I2C_GID` เปิด `/dev/i2c-1` ได้ | ยังไม่ได้ทดสอบ | [ ] |
| `python -m app.collect.recorder` ใน container อ่าน MPU6050 ได้ achieved rate ใกล้ 1 kHz, coverage >= 0.90 (พอร์ตจาก `prototype/collect_data.py` ที่เคยใช้ได้บน Pi) | ยังไม่ได้ทดสอบใน container | [ ] |
| CSV ที่ได้ใช้กับ `prototype/train_all.py` ได้โดยไม่แก้ | ยังไม่ได้ทดสอบ | [ ] |
| child process recorder ภายใต้ `read_only: true` + `cap_drop: ALL` เขียนได้เฉพาะ `/data/collect` | ยังไม่ได้ทดสอบ | [ ] |

## เพิ่มจากวัดสด, โมเดล, บทบาท, สลับ Wi-Fi/hotspot (2026-12-01) — ยังไม่ได้ทดสอบบน Pi จริง
| รายการ | ค่า | ยืนยันแล้ว |
|---|---|---|
| วัดสดบนมอเตอร์ที่เดินอยู่: ปรับแกนด้วยค่าเฉลี่ย 3 วินาที (ไม่ตรวจความนิ่ง) ให้ RMS ใกล้ค่าจากระบบเก่า (`liveplot.py`) | ยังไม่ได้ทดสอบ | [ ] |
| CPU ของ Pi 5 ขณะวัดสด (polling 1 kHz + คำนวณ 1 ครั้ง/วินาที) และ RAM ของ container | TBD | [ ] |
| `onnxruntime` มี wheel aarch64 สำหรับ Python 3.11 และ image build ผ่าน; โหลด `ml/models` แล้ว `GET /measure/live/frame` มี `model_loaded: true` | ยังไม่ได้ทดสอบบน Pi | [ ] |
| ผลทำนายสดตรงกับ `prototype/predict_onnx.py` บน CSV ที่เก็บจากเครื่องเดียวกัน (ผ่านเทสต์เฉพาะรูปทรงผลลัพธ์กับโมเดลจริง ไม่ใช่ความถูกต้องของการทำนาย) | ยังไม่ได้ทดสอบ | [ ] |
| `GET /device/status` รายงาน `sensor_ok` จริง (อ่าน WHO_AM_I จาก container) และไม่ชนกับการวัดสด/เก็บข้อมูล | ยังไม่ได้ทดสอบ | [ ] |
| host service: คำสั่ง `INFO`, `SAVED`, `SCAN`, `UP`, `HOTSPOT`, `CONNECT` ทำงานตามที่ `vimpac-wifi-handler.sh` อธิบาย (ทดสอบแต่ละคำสั่งด้วย socat) | ยังไม่ได้ทดสอบ | [ ] |
| `KillMode=process` ทำให้งานเบื้องหลังของ CONNECT/UP/HOTSPOT รอดหลัง handler จบ และ `RestrictAddressFamilies=AF_UNIX` พอสำหรับ nmcli | ยังไม่ได้ทดสอบ | [ ] |
| `nmcli --ask device wifi connect` อ่านรหัสผ่านจาก stdin ได้ใน NetworkManager เวอร์ชันบน Pi | ยังไม่ได้ทดสอบ | [ ] |
| ปิด hotspot จากเว็บแล้ว Pi กลับไปต่อ Wi-Fi ที่จำไว้ได้ (`nmcli device connect wlan0`) และเปิด hotspot จากเว็บแล้ว SSID/IP ตรงกับหน้าเครือข่าย | ยังไม่ได้ทดสอบ | [ ] |
| ผู้ใช้ `user` เข้าหน้าเก็บข้อมูล/เครือข่ายไม่ได้ (403) และผู้ใช้คนแรกที่สร้างผ่าน CLI เป็น `super_admin` | ผ่านเทสต์อัตโนมัติ | [x] |

## เพิ่มจากหน้า 6-axis motion (gyro) — ต้องยืนยันบน Pi จริง
| รายการ | ค่า | ยืนยันแล้ว |
|---|---|---|
| อ่าน 14 byte (accel+temp+gyro) จาก 0x3B ได้ทันที่ 1 kHz ไหม (ดู `motion.rateHz` ในหน้า 6-axis motion; ที่ I2C 100 kHz น่าจะไม่ทัน ต้องตั้ง `dtparam=i2c_arm_baudrate=400000`) | TBD | [ ] |
| ทิศและเครื่องหมายของแกน gyro ตรงกับแกน accel บนบอร์ดที่ใช้ (กฎมือขวา) | TBD | [ ] |
| GYRO_CONFIG (0x1B) = 0 ให้ ±250 °/s และ 131 LSB/(°/s) ตามดาต้าชีต | จากความจำ ยังไม่ได้เทียบ | [ ] |
| ระยะขจัดที่ 10–20 Hz ไม่ถูก noise ของ accelerometer กลบ (เทียบกับเครื่องวัด displacement จริงถ้ามี) | TBD | [ ] |

## เพิ่มจากการตั้งเวลาสำรอง (vimpac-timesync) — ต้องยืนยันบน Pi จริง
| รายการ | ค่า | ยืนยันแล้ว |
|---|---|---|
| เครือข่ายที่ใช้จริงบล็อก NTP (UDP 123) ไหม (`timedatectl timesync-status`, `journalctl -u systemd-timesyncd -b`) | TBD | [ ] |
| `curl -sI http://www.google.com` ฯลฯ ได้ header `Date` บนเครือข่ายนั้น (บางที่ HTTP ถูก proxy/captive portal ดัก) | TBD | [ ] |
| systemd unit รันได้ภายใต้ `CapabilityBoundingSet=CAP_SYS_TIME` + `ProtectSystem=full` และ `fake-hwclock save` เขียนไฟล์ได้ | ยังไม่ได้ทดสอบ | [ ] |
| หลังถอดปลั๊กแล้วเสียบใหม่ เวลาถูกภายใน ~1 นาที (`journalctl -u vimpac-timesync -b`) | TBD | [ ] |

## เพิ่มจากเซนเซอร์อ้างอิง HS-421T ผ่าน Arduino (หน้า Calibration) — ต้องยืนยันบนของจริง
เอกสาร: `docs/hs-reference-setup.md` · การตัดสินใจ: `docs/decisions/0013-hs-reference-sensor.md` โค้ดฝั่ง Pi ผ่านเทสต์ด้วยตัวจำลองพอร์ตเท่านั้น
| รายการ | ค่า | ยืนยันแล้ว |
|---|---|---|
| ดาต้าชีตของ **HS-421T** เอง (อ่านจากชีต HS-421S ซีรีส์เดียวกัน: AC acceleration สายแดง 100 mV/g, bias ราว 3 V, 2 Hz–10 kHz ±5%, ไฟเลี้ยง 15–30 V; 4–20 mA เป็น RMS ความเร็วที่คำนวณแล้ว) ตรงกับตัวจริงที่ใช้ และสีสาย/สายอุณหภูมิ | ต้องเทียบกับฉลาก/ดาต้าชีตจริง | [ ] |
| ความต้านทานเอาต์พุตของสาย AC (ชีตไม่ระบุ) ต่อ R1 1 kΩ โดยไม่ใส่ตัวตามแรงดันได้ไหม | TBD | [ ] |
| bias จริงของสาย AC (วัดตอนเครื่องดับ, ควรอยู่ใน 0–5 V) | TBD | [ ] |
| รหัสช่วงบนตัวจริงเป็น 020 (0–20 mm/s) ตามที่โปรเจกต์ตั้งใจ | ผู้ใช้แจ้งว่าน่าจะเป็น 020 ยังไม่ได้ตรวจกับฉลาก | [ ] |
| ตัวขยาย ×5 (ช่วง 020) ตาม `docs/hs-reference-setup.md` หัวข้อ 3.3 ประกอบและวัดแล้ว สัญญาณไม่ชนปลายช่วงที่ 20 mm/s RMS (ออกแบบจากการคำนวณ ยังไม่ได้ลอง) | ยังไม่ได้ทำ | [ ] |
| `tools/arduino/hs_reference/hs_reference.ino` คอมไพล์ผ่านบน Uno/Nano (ATmega328P) | ยังไม่ได้คอมไพล์ | [ ] |
| Arduino ส่งตัวอย่างครบ 1 kHz ที่ 500000 baud (Samples lost ≈ 0% ในหน้า Calibration) | ยังไม่ได้ทดสอบ | [ ] |
| ความคลาดเคลื่อนของนาฬิกา Arduino (พีค 2× ความถี่ไฟควรอยู่ที่ 100 Hz) | TBD | [ ] |
| noise พื้นของชุดอ่านอ้างอิงตอนเครื่องดับ (ADC 10 บิต, ความไว mV/g เท่านั้นพอไหม หรือต้องมีตัวขยาย) | TBD | [ ] |
| ตัวกรอง RC (1 kΩ + 0.22 µF, fc ≈ 723 Hz) ลด aliasing พอสำหรับเครื่องที่ใช้จริง | TBD | [ ] |
| ชื่ออุปกรณ์จริงบน Pi (`/dev/ttyACM0` หรือ `/dev/ttyUSB0`) และ gid ของกลุ่ม `dialout` (`DIALOUT_GID`) | TBD | [ ] |
| uid 10001 ในคอนเทนเนอร์เปิดพอร์ตได้ผ่าน `group_add` และ `docker-compose.hs.yml` (ยังไม่เคยรัน `docker compose config` เพราะเครื่องพัฒนาไม่มี Docker) | ยังไม่ได้ทดสอบ | [ ] |
| Uno รีเซ็ตเมื่อเปิดพอร์ต: `Start reading` เชื่อมต่อได้ภายใน 8 วินาที | ยังไม่ได้ทดสอบ | [ ] |
| การรัน GY-521 live และตัวอ้างอิงพร้อมกันไม่ทำให้อัตราสุ่มของ GY-521 ตก (ดู Sample rate ในหน้า 6-axis motion เทียบ) | TBD | [ ] |
| ผลต่างของ GY-521 เทียบตัวอ้างอิงในหลายสภาวะ (เกณฑ์ยอมรับกำหนดก่อนวัด) | ยังไม่ได้วัด | [ ] |
| การชดเชยผลตอบสนองของวงจร (หัวข้อ 7.1) ถูกต้องบนของจริง: ป้อนไซน์ความถี่ที่รู้ค่า (เช่น 25/100/200 Hz) เข้าวงจรจริง เทียบกับค่าที่คำนวณ ว่าตรงภายใน 2% (เทสต์อัตโนมัติพิสูจน์เฉพาะสูตร ไม่ได้พิสูจน์วงจรจริง) | ยังไม่ได้ทดสอบ | [ ] |
| วัด R1, C1, R3, C2 จริงและกรอก cutoff ในหน้า Sensor mapping ตามค่าที่วัด | ยังไม่ได้ทำ | [ ] |
| firmware ส่ง `os=8` ในบรรทัดเริ่มต้นและหน้า Calibration แสดง "Corrected for 8× averaging" | ยังไม่ได้ทดสอบกับบอร์ดจริง | [ ] |
