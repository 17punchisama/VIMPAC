"""Request models for the Measure, Wi-Fi saved-network and hotspot endpoints (mirror contracts/openapi.yaml)."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

_CTRL = re.compile(r"[\x00-\x1f\x7f]")
_CODE = r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,31}$"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MeasureMachineIn(_Strict):
    id: Annotated[str, StringConstraints(strip_whitespace=True, pattern=_CODE)]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    kw: Annotated[float, Field(gt=0, le=10000)]
    base: Literal["rigid", "flex"]
    rpm: Annotated[float | None, Field(gt=0, le=100000)] = None
    supply_hz: Annotated[float | None, Field(gt=0, le=1000)] = None
    custom_limit: Annotated[float | None, Field(gt=0, le=1000)] = None

    @field_validator("name")
    @classmethod
    def _name_no_control(cls, v: str) -> str:
        if _CTRL.search(v):
            raise ValueError("control characters")
        return v


class MeasurePrediction(_Strict):
    label: Annotated[str, StringConstraints(max_length=40)]
    confidence: Annotated[float, Field(ge=0, le=1)]
    probs: dict[Annotated[str, StringConstraints(max_length=40)], Annotated[float, Field(ge=0, le=1)]]


class MeasureSessionIn(_Strict):
    machine_id: Annotated[str, StringConstraints(strip_whitespace=True, pattern=_CODE)]
    at: Annotated[str, StringConstraints(min_length=10, max_length=40)]
    duration_s: Annotated[int, Field(ge=1, le=86400)]
    rms: Annotated[float, Field(ge=0, le=10000)]
    cnn: MeasurePrediction | None = None
    xgb: MeasurePrediction | None = None


class LiveSetupRequest(_Strict):
    rpm: Annotated[float | None, Field(gt=0, le=100000)] = None
    supply_hz: Annotated[float | None, Field(gt=0, le=1000)] = None


class LiveStartRequest(LiveSetupRequest):
    gyro: bool = False  # 6-axis motion screen (super_admin): also read the gyroscope


class WifiSavedConnectRequest(_Strict):
    ssid: Annotated[str, StringConstraints(min_length=1, max_length=32)]


class HotspotRequest(_Strict):
    on: bool
