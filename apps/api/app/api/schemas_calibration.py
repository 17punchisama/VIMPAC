"""Request models for the calibration endpoints (mirror contracts/openapi.yaml)."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class HsPointIn(_Strict):
    volts: Annotated[float, Field(ge=0, le=10)]
    value: Annotated[float, Field(ge=-1e6, le=1e6)]


class HsConfigIn(_Strict):
    a: HsPointIn
    b: HsPointIn

    @model_validator(mode="after")
    def _distinct(self) -> HsConfigIn:
        if self.a.volts == self.b.volts or self.a.value == self.b.value:
            raise ValueError("the two points must differ")
        return self


class HsStartRequest(_Strict):
    duration_s: Annotated[int | None, Field(ge=10, le=600)] = 30  # None: live view only, nothing stored
    point: Annotated[str, Field(max_length=80)] = ""
    machine_id: Annotated[str | None, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._ -]{0,31}$")] = None
