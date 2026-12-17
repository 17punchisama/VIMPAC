"""Settings read from environment variables. No secrets are held here, and none are ever logged."""

from __future__ import annotations

import os
from dataclasses import dataclass

from app.core.clientip import parse_trusted_proxies


def _bool(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_origins(raw: str) -> tuple[str, ...]:
    out: list[str] = []
    for item in raw.split(","):
        item = item.strip().lower()
        if not item:
            continue
        if "*" in item or not (item.startswith("https://") or item.startswith("http://")) or item.count("/") != 2:
            raise ValueError("VIMPAC_ALLOWED_ORIGINS entries must be exact origins like https://name.vimpac.site")
        out.append(item)
    return tuple(out)


@dataclass(frozen=True)
class Settings:
    db_path: str = "/data/vimpac.db"
    host: str = "0.0.0.0"  # noqa: S104 - inside the container; compose publishes on loopback only
    port: int = 8000
    device_id: str = ""
    session_ttl_seconds: int = 8 * 3600
    # ADR 0004 option 1: cookie is HttpOnly + SameSite=Strict + Secure. Secure may be disabled ONLY for
    # local plain-HTTP development (VIMPAC_COOKIE_SECURE=false).
    cookie_secure: bool = True
    # Exact-match allowed Origins (scheme://host[:port]) for state-changing requests and /live. No wildcard.
    allowed_origins: tuple[str, ...] = ()
    # CIDRs of reverse proxies (cloudflared) whose CF-Connecting-IP header is believed. Empty = trust nobody.
    trusted_proxies: tuple[str, ...] = ()
    login_max_failures: int = 5  # consecutive failures per (username, IP) before the backoff starts
    login_backoff_max_seconds: int = 300  # cap of the 1s, 2s, 4s ... wait after repeated failures
    login_rate_limit: int = 10  # attempts per window per client IP
    login_rate_window_seconds: int = 300
    api_rate_limit: int = 240  # requests per window per client IP (all endpoints)
    api_rate_window_seconds: int = 60
    busy_timeout_ms: int = 5000
    hash_concurrency: int = 2  # max parallel argon2 hash/verify operations (64 MiB each); see core/security.py
    hash_wait_seconds: float = 3.0  # a saturated gate answers 429 rate_limited after this wait
    retention_days: int = 30  # feature windows, scores, events, raw captures
    retention_interval_seconds: int = 3600
    raw_capture_max_count: int = 200
    # audit_log bounds (ADR 0005): age applies to time-synced rows only and never removes the newest 1000 rows.
    audit_retention_days: int = 365
    audit_max_rows: int = 100_000
    audit_login_failed_max_rows: int = 10_000  # auth.login_failed rows are capped separately (attacker-controlled)
    loginfail_max_keys: int = 5_000  # login backoff states kept in `settings`
    recent_window_seconds: int = 60  # a machine with no window newer than this has state no_data
    # Placeholders: real allowed values must be confirmed on the Pi (docs/hardware-checklist.md).
    default_sample_rate_hz: float = 500.0
    default_range_g: int = 4
    wifi_socket_path: str = "/run/vimpac/wifi.sock"
    models_dir: str = ""  # folder with meta.json, xgboost.onnx, cnn1d.onnx (VIMPAC_MODELS_DIR); empty = no models
    real_sensor: bool = (
        False  # VIMPAC_REAL_SENSOR=1: probe the MPU-6050 for /device/status (set by the Pi compose file)
    )
    collect_dir: str = "/data/collect"  # training-data CSVs (VIMPAC_COLLECT_DIR); inside the writable /data volume
    # HS reference sensor on an ADS1115 (docs/hs-reference-setup.md): VIMPAC_HS_I2C_BUS / _RDY_GPIO / _GPIOCHIP
    hs_i2c_bus: int = 1  # the same bus as the MPU-6050 (address 0x48 vs 0x68)
    hs_rdy_gpio: int = 17
    hs_gpiochip: str = "/dev/gpiochip0"
    web_dir: str = ""  # built dashboard (VIMPAC_WEB_DIR, /app/web in the image); empty/no index.html = static off
    time_synced: bool = False  # conservative: unsynced until a trusted source says otherwise

    def effective_allowed_origins(self) -> tuple[str, ...]:
        """Configured origins; falls back to this device's own https origin when only DEVICE_ID is set."""
        if self.allowed_origins:
            return self.allowed_origins
        # Browsers send the Origin host in lower case (the check lower-cases it too), so lower-case here as well.
        return (f"https://{self.domain.lower()}",) if self.device_id else ()

    @property
    def domain(self) -> str:
        return f"{self.device_id}.vimpac.site" if self.device_id else ""

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> Settings:
        e = os.environ if env is None else env
        d = cls()

        def i(key: str, default: int) -> int:
            raw = e.get(key)
            return int(raw) if raw not in (None, "") else default

        origins = _parse_origins(e.get("VIMPAC_ALLOWED_ORIGINS", ""))
        return cls(
            allowed_origins=origins,
            trusted_proxies=tuple(
                str(n) for n in parse_trusted_proxies(e.get("VIMPAC_TRUSTED_PROXIES", "").split(","))
            ),
            db_path=e.get("VIMPAC_DB_PATH", d.db_path),
            host=e.get("VIMPAC_HOST", d.host),
            port=i("VIMPAC_PORT", d.port),
            hash_concurrency=i("VIMPAC_HASH_CONCURRENCY", d.hash_concurrency),
            hash_wait_seconds=float(e.get("VIMPAC_HASH_WAIT_SECONDS") or d.hash_wait_seconds),
            device_id=e.get("DEVICE_ID", d.device_id),
            session_ttl_seconds=i("VIMPAC_SESSION_TTL_SECONDS", d.session_ttl_seconds),
            cookie_secure=_bool(e.get("VIMPAC_COOKIE_SECURE"), True),
            login_max_failures=i("VIMPAC_LOGIN_MAX_FAILURES", d.login_max_failures),
            login_backoff_max_seconds=i("VIMPAC_LOGIN_BACKOFF_MAX_SECONDS", d.login_backoff_max_seconds),
            login_rate_limit=i("VIMPAC_LOGIN_RATE_LIMIT", d.login_rate_limit),
            api_rate_limit=i("VIMPAC_API_RATE_LIMIT", d.api_rate_limit),
            retention_days=i("VIMPAC_RETENTION_DAYS", d.retention_days),
            raw_capture_max_count=i("VIMPAC_RAW_CAPTURE_MAX_COUNT", d.raw_capture_max_count),
            audit_retention_days=i("VIMPAC_AUDIT_RETENTION_DAYS", d.audit_retention_days),
            audit_max_rows=i("VIMPAC_AUDIT_MAX_ROWS", d.audit_max_rows),
            audit_login_failed_max_rows=i("VIMPAC_AUDIT_LOGIN_FAILED_MAX_ROWS", d.audit_login_failed_max_rows),
            loginfail_max_keys=i("VIMPAC_LOGINFAIL_MAX_KEYS", d.loginfail_max_keys),
            wifi_socket_path=e.get("WIFI_SOCKET_PATH", d.wifi_socket_path),
            collect_dir=e.get("VIMPAC_COLLECT_DIR", d.collect_dir),
            models_dir=e.get("VIMPAC_MODELS_DIR", d.models_dir),
            real_sensor=_bool(e.get("VIMPAC_REAL_SENSOR"), d.real_sensor),
            hs_i2c_bus=int(e.get("VIMPAC_HS_I2C_BUS", d.hs_i2c_bus)),
            hs_rdy_gpio=int(e.get("VIMPAC_HS_RDY_GPIO", d.hs_rdy_gpio)),
            hs_gpiochip=e.get("VIMPAC_HS_GPIOCHIP", d.hs_gpiochip),
            web_dir=e.get("VIMPAC_WEB_DIR", d.web_dir),
            time_synced=_bool(e.get("VIMPAC_TIME_SYNCED"), d.time_synced),
        )
