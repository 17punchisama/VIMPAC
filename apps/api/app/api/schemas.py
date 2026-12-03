"""Pydantic models for request validation and responses (mirror contracts/openapi.yaml)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Username = Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^[A-Za-z0-9._-]{3,32}$")]
_CTRL = re.compile(r"[\x00-\x1f\x7f]")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginRequest(_Strict):
    username: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=64)]
    password: Annotated[str, Field(min_length=1, max_length=256, repr=False)]


NewPassword = Annotated[str, Field(min_length=10, max_length=128, repr=False)]
Role = Literal["user", "super_admin"]


class CreateUserRequest(_Strict):
    username: Username
    password: NewPassword
    role: Role = "user"


class SetRoleRequest(_Strict):
    role: Role


class ResetPasswordRequest(_Strict):
    password: NewPassword


class ChangePasswordRequest(_Strict):
    current_password: Annotated[str, Field(min_length=1, max_length=256, repr=False)]
    new_password: NewPassword


class AuditEntry(BaseModel):
    id: int
    at: str
    time_synced: bool
    username: str | None
    action: str
    target: str | None
    detail: str | None


class User(BaseModel):
    id: int
    username: str
    role: Literal["user", "super_admin"] = "user"
    created_at: str


class CreateMachineRequest(_Strict):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]

    @field_validator("name")
    @classmethod
    def _no_control(cls, v: str) -> str:
        if _CTRL.search(v):
            raise ValueError("control characters")
        return v


class Machine(BaseModel):
    id: int
    name: str
    state: Literal["normal", "watch", "anomaly", "no_data"]
    active: bool
    last_update: str | None
    has_baseline: bool


class MachineSummary(BaseModel):
    normal: int = 0
    watch: int = 0
    anomaly: int = 0
    no_data: int = 0
    total: int = 0


class BaselineStopRequest(_Strict):
    cancel: bool = False


class BaselineStatus(BaseModel):
    state: Literal["idle", "collecting", "ready"]
    windows_collected: int
    window_count: int | None
    created_at: str | None


class DetectorSettingsRequest(BaseModel):
    # Contract: unknown fields are rejected (422) except the readOnly model_name / model_version, which are
    # accepted (the client may echo the GET body) and ignored.
    model_config = ConfigDict(extra="forbid", protected_namespaces=())
    detector: Literal["statistical", "ml"]
    sensitivity: Literal["low", "medium", "high"]
    consecutive_windows: int | None = Field(default=None, ge=1, le=100)
    model_name: str | None = Field(default=None, max_length=128, exclude=True)
    model_version: str | None = Field(default=None, max_length=64, exclude=True)


class DetectorSettings(BaseModel):
    detector: str
    sensitivity: str
    consecutive_windows: int | None
    model_name: str | None = None
    model_version: str | None = None


class SensorConfig(_Strict):
    # Upper bound = MPU6050 accelerometer output rate (about 1 kHz, datasheet); allowed values TBD on Pi.
    sample_rate_hz: Annotated[float, Field(gt=0, le=1000)]
    range_g: Literal[2, 4, 8, 16]


class ModelInfo(BaseModel):
    model_name: str
    version: str
    checksum_ok: bool


class DeviceInfo(BaseModel):
    device_id: str
    domain: str
    sensor_model: str


class DeviceStatus(BaseModel):
    active_machine_id: int | None
    state: Literal["normal", "watch", "anomaly", "no_data"] | None
    last_update: str | None
    time_synced: bool
    sensor_ok: bool
    remote_ok: bool


class NetworkStatus(BaseModel):
    wifi_connected: bool
    ssid: str | None
    remote_connected: bool


class WifiConnectRequest(_Strict):
    ssid: Annotated[str, StringConstraints(min_length=1, max_length=32)]
    password: Annotated[str | None, Field(default=None, min_length=8, max_length=63, repr=False)]


class Event(BaseModel):
    id: int
    started_at: str
    ended_at: str | None
    machine_id: int
    kind: Literal["anomaly", "error"]
    time_synced: bool
    peak_score: float | None
    false_alarm: bool
    has_raw: bool
    detector: str | None
    sensitivity: str | None


class FeatureWindow(BaseModel):
    window_index: int
    time: str | None  # NOTE: contract says non-null; schema allows NULL wall_time (see report)
    time_synced: bool
    features: dict[str, Any]


class AnomalyScore(BaseModel):
    window_index: int
    time: str | None
    detector: Literal["statistical", "ml"]
    score: float
    threshold: float


class TimeRange(BaseModel):
    start: str | None = None
    end: str | None = None


def iso_or_none(dt: datetime | None) -> str | None:
    from app.core.clock import to_iso

    return to_iso(dt) if dt else None


class CollectRequest(_Strict):
    label: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, pattern=r"^[A-Za-z0-9_-]{1,32}$")]
    duration_s: Annotated[int, Field(ge=5, le=600)]
    filename: Annotated[str | None, StringConstraints(max_length=80)] = None
    machine: Annotated[str | None, StringConstraints(max_length=64)] = None
