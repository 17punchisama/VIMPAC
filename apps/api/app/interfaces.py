"""Plug-in points for code owned by other agents, plus null implementations used until they exist.

sensor-signal implements SensorService, LiveSource and (with ml-anomaly) BaselineBuilder; ml-anomaly
implements ModelRegistry. The API only depends on these protocols.
"""

from __future__ import annotations

import asyncio
import socket
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any, Protocol


class SensorService(Protocol):
    def latest_signal(self) -> dict[str, Any] | None:
        """Latest waveform/spectrum of the active machine, or None when nothing is available."""

    def apply_config(self, sample_rate_hz: float, range_g: int) -> None:
        """Apply new config; the reader must start a new capture session."""

    def on_machine_activated(self, machine_id: int) -> None:
        """The sensor is now mounted on this machine; the reader must start a new capture session."""

    def sensor_ok(self) -> bool: ...


class LiveSource(Protocol):
    def subscribe(self) -> AsyncIterator[dict[str, Any]]:
        """Async iterator of LiveFrame dicts for the active machine."""


@dataclass(frozen=True)
class BaselineResult:
    window_count: int
    params_json: str


class BaselineBuilder(Protocol):
    def build(self, baseline_id: int) -> BaselineResult | None:
        """Build the baseline from collected windows. None = cannot build (not enough/complete windows)."""


@dataclass(frozen=True)
class ModelInfo:
    model_name: str
    version: str
    checksum_ok: bool


class ModelRegistry(Protocol):
    def active_model(self) -> ModelInfo | None: ...


class ClockProbe(Protocol):
    def time_synced(self) -> bool: ...


class RemoteProbe(Protocol):
    def remote_connected(self) -> bool: ...


class WifiUnavailable(Exception):
    """Host service not reachable."""


class WifiNotImplemented(Exception):
    """Stretch goal (stage 3): not available in the MVP."""


@dataclass(frozen=True)
class WifiStatus:
    connected: bool
    ssid: str | None


class HostWifi(Protocol):
    def status(self) -> WifiStatus: ...
    def scan(self) -> list[dict[str, Any]]: ...
    def connect(self, ssid: str, password: str) -> None: ...


# ---- null implementations (no sensor / analysis yet) ----


class NullSensor:
    def latest_signal(self) -> dict[str, Any] | None:
        return None

    def apply_config(self, sample_rate_hz: float, range_g: int) -> None:
        return None

    def on_machine_activated(self, machine_id: int) -> None:
        return None

    def sensor_ok(self) -> bool:
        return False


class NullLive:
    async def subscribe(self) -> AsyncIterator[dict[str, Any]]:
        while True:  # no frames until sensor-signal plugs in; the connection is kept open
            await asyncio.sleep(3600)
            yield {}  # pragma: no cover


class NullBaselineBuilder:
    def build(self, baseline_id: int) -> BaselineResult | None:
        return None


class NullModels:
    def active_model(self) -> ModelInfo | None:
        return None


class FixedClock:
    def __init__(self, synced: bool) -> None:
        self._synced = synced

    def time_synced(self) -> bool:
        return self._synced


class FixedRemote:
    """TODO: no probe for the cloudflared tunnel exists yet; reports not connected."""

    def remote_connected(self) -> bool:
        return False


class UnixSocketWifi:
    """Client for the host Wi-Fi service (infrastructure/host/vimpac-wifi-handler.sh).

    Fixed command set only. MVP uses STATUS (read-only). SCAN and CONNECT are stretch goal stage 3 and
    are deliberately not sent: the API returns 501. No free-form command is ever built from user input.
    """

    def __init__(self, path: str, timeout: float = 3.0) -> None:
        self.path = path
        self.timeout = timeout

    def _request(self, line: str) -> list[str]:
        if not hasattr(socket, "AF_UNIX"):
            raise WifiUnavailable()
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(self.timeout)
                s.connect(self.path)
                s.sendall((line + "\n").encode("ascii"))
                s.shutdown(socket.SHUT_WR)
                data = b""
                while len(data) < 65536:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    data += chunk
        except OSError as exc:
            raise WifiUnavailable() from exc
        lines = data.decode("utf-8", "replace").splitlines()
        if not lines or lines[0] != "OK":
            raise WifiUnavailable()
        return lines[1:]

    def status(self) -> WifiStatus:
        fields: dict[str, str] = {}
        for ln in self._request("STATUS"):
            key, _, value = ln.partition(":")
            fields[key] = value
        state = fields.get("GENERAL.STATE", "")
        ssid = fields.get("GENERAL.CONNECTION") or None
        connected = state.startswith("100") and ssid not in (None, "--")
        return WifiStatus(connected=connected, ssid=ssid if connected else None)

    def scan(self) -> list[dict[str, Any]]:
        raise WifiNotImplemented()

    def connect(self, ssid: str, password: str) -> None:
        raise WifiNotImplemented()


@dataclass
class Services:
    sensor: SensorService = field(default_factory=NullSensor)
    live: LiveSource = field(default_factory=NullLive)
    baseline_builder: BaselineBuilder = field(default_factory=NullBaselineBuilder)
    models: ModelRegistry = field(default_factory=NullModels)
    clock: ClockProbe = field(default_factory=lambda: FixedClock(False))
    remote: RemoteProbe = field(default_factory=FixedRemote)
    wifi: HostWifi | None = None
