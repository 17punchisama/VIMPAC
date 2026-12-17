"""Request models for the calibration endpoints (mirror contracts/openapi.yaml)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HsPointIn(_Strict):
    volts: Annotated[float, Field(ge=0, le=10)]
    value: Annotated[float, Field(ge=-1e6, le=1e6)]


class HsConfigIn(_Strict):
    quantity: Literal["accel_g", "velocity_mms"]
    a: HsPointIn
    b: HsPointIn
    lowpass_hz: Annotated[float | None, Field(gt=0, le=100000)] = None
    highpass_hz: Annotated[float | None, Field(gt=0, le=100000)] = None

    @model_validator(mode="after")
    def _distinct(self) -> HsConfigIn:
        if self.a.volts == self.b.volts or self.a.value == self.b.value:
            raise ValueError("the two points must differ")
        return self


class HsStartRequest(_Strict):
    rpm: Annotated[float | None, Field(gt=0, le=100000)] = None
    supply_hz: Annotated[float | None, Field(gt=0, le=1000)] = None
