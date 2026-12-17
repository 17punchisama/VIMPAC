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
    def info(self) -> dict[str, Any]: ...
    def saved(self) -> list[dict[str, Any]]: ...
    def activate(self, ssid: str) -> None: ...
    def hotspot(self, on: bool) -> None: ...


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


def _split_nmcli(line: str) -> list[str]:
    """Split a `nmcli -t` line on unescaped colons and undo the \\: and \\\\ escapes."""
    out, cur, i = [], [], 0
    while i < len(line):
        ch = line[i]
        if ch == "\\" and i + 1 < len(line):
            cur.append(line[i + 1])
            i += 2
            continue
        if ch == ":":
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
        i += 1
    out.append("".join(cur))
    return out


def _clean(value: str, what: str) -> str:
    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError(what)
    return value


class UnixSocketWifi:
    """Client for the host Wi-Fi service (infrastructure/host/vimpac-wifi-handler.sh).

    Fixed command set only; no free-form command is ever built from user input. Values are checked for control
    characters (tab and newline are the protocol separators) before they are sent.
    """

    def __init__(self, path: str, timeout: float = 3.0) -> None:
        self.path = path
        self.timeout = timeout

    def _request(self, line: str, timeout: float | None = None) -> list[str]:
        if not hasattr(socket, "AF_UNIX"):
            raise WifiUnavailable()
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(timeout or self.timeout)
                s.connect(self.path)
                s.sendall((line + "\n").encode("utf-8"))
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

    def info(self) -> dict[str, Any]:
        f: dict[str, str] = {}
        for ln in self._request("INFO"):
            key, _, value = ln.partition(":")
            f[key] = value
        sig = f.get("SIGNAL", "")
        return {
            "hostname": f.get("HOSTNAME") or None,
            "ip": f.get("IP") or None,
            "signal": int(sig) if sig.isdigit() else None,
            "hotspot_ssid": f.get("HOTSPOT_SSID") or None,
            "hotspot_on": f.get("HOTSPOT_ON") == "yes",
            "hotspot_ip": f.get("HOTSPOT_IP") or None,
        }

    def scan(self) -> list[dict[str, Any]]:
        best: dict[str, dict[str, Any]] = {}
        for ln in self._request("SCAN", timeout=20):
            parts = _split_nmcli(ln)
            if len(parts) < 3 or not parts[0]:
                continue
            ssid, signal, sec = parts[0], parts[1], parts[2]
            item = {"ssid": ssid, "signal": int(signal) if signal.isdigit() else 0, "secured": sec not in ("", "--")}
            if ssid not in best or item["signal"] > best[ssid]["signal"]:
                best[ssid] = item
        return sorted(best.values(), key=lambda x: -x["signal"])

    def saved(self) -> list[dict[str, Any]]:
        out = []
        for ln in self._request("SAVED"):
            parts = _split_nmcli(ln)
            if len(parts) < 3 or not parts[0]:
                continue
            ts = parts[2]
            out.append(
                {
                    "ssid": parts[0],
                    "active": parts[1] == "yes",
                    "last_used": int(ts) if ts.isdigit() and int(ts) else None,
                }
            )
        return out

    def connect(self, ssid: str, password: str) -> None:
        self._request(f"CONNECT\t{_clean(ssid, 'ssid')}\t{_clean(password, 'password')}")

    def activate(self, ssid: str) -> None:
        self._request(f"UP\t{_clean(ssid, 'ssid')}")

    def hotspot(self, on: bool) -> None:
        self._request("HOTSPOT\t" + ("on" if on else "off"))


@dataclass
class Services:
    sensor: SensorService = field(default_factory=NullSensor)
    live: LiveSource = field(default_factory=NullLive)
    baseline_builder: BaselineBuilder = field(default_factory=NullBaselineBuilder)
    models: ModelRegistry = field(default_factory=NullModels)
    clock: ClockProbe = field(default_factory=lambda: FixedClock(False))
    remote: RemoteProbe = field(default_factory=FixedRemote)
    wifi: HostWifi | None = None
    collect: Any = None  # app.collect.manager.CollectManager; created by create_app when None
    live_measure: Any = None  # app.live.measurer.LiveMeasurer; created by create_app when None
    hs: Any = None  # app.calibration.hs.HsMeasurer (reference sensor); created by create_app when None
