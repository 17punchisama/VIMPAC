# tools

`provision-device.py` (not written yet) runs on the **developer machine only**. It reads the Cloudflare
API token from the developer's environment, creates the tunnel and DNS record, and writes the per-device
tunnel token and DEVICE_ID into that Pi's `.env`. It must never be copied into the Pi image, and any
file holding the API token must stay outside Git. See docs/architecture/mvp.md section 7.
