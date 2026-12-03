"""API-side control of the recorder worker (one recording at a time).

The worker is a child process started with a FIXED argv list (no shell, user values only as `--key=value`
arguments after validation). It is controlled over stdin (`record`) and reports over stdout (`@@VIMPAC {json}`).
"""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any, BinaryIO

from app.collect.recorder import PREFIX, safe_csv_name

FILE_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
_CTRL = re.compile(r"[\x00-\x1f\x7f]")
MIN_FREE_BYTES = 100 * 1024 * 1024
WAIT_TIMEOUT_S = 600.0  # the operator never pressed "record": release the sensor
MAX_RECORDINGS_LISTED = 200


class CollectBusy(Exception):
    """A recording is already running."""


class CollectState(Exception):
    """The requested step is not valid in the current state."""


class StorageLow(Exception):
    """Not enough free disk space to start."""


def _default_command(args: list[str]) -> list[str]:
    return [sys.executable, "-u", "-m", "app.collect.recorder", *args]


def _read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []


def _sample_id(meta_line: str) -> int | None:
    try:
        return int(json.loads(meta_line)["sample_id"])
    except (ValueError, KeyError, TypeError):
        return None


class CollectManager:
    def __init__(
        self,
        directory: str,
        command: Callable[[list[str]], list[str]] = _default_command,
        monotonic: Callable[[], float] = time.monotonic,
        min_free_bytes: int = MIN_FREE_BYTES,
        wait_timeout_s: float = WAIT_TIMEOUT_S,
    ) -> None:
        self.dir = Path(directory)
        self._command = command
        self._mono = monotonic
        self._min_free = min_free_bytes
        self._wait_timeout = wait_timeout_s
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._st: dict[str, Any] = self._idle()
        self._recording_since: float | None = None
        self._waiting_since: float | None = None
        self.before_start: Callable[[], None] | None = None  # e.g. stop a live session that holds the sensor

    @staticmethod
    def _idle() -> dict[str, Any]:
        return {"state": "idle", "label": None, "filename": None, "duration_s": None, "message": None, "result": None}

    # ---- status ----
    def status(self) -> dict[str, Any]:
        with self._lock:
            self._check_waiting_timeout()
            st = dict(self._st)
            elapsed = 0.0
            if st["state"] == "recording" and self._recording_since is not None:
                elapsed = min(float(st["duration_s"] or 0), self._mono() - self._recording_since)
            elif st["state"] in ("saving", "done"):
                elapsed = float(st["duration_s"] or 0)
            st["elapsed_s"] = round(elapsed, 1)
            return st

    def busy(self) -> bool:
        with self._lock:
            return self._st["state"] in ("calibrating", "waiting", "recording", "saving")

    # ---- control ----
    def start(self, label: str, duration_s: int, filename: str | None, machine: str | None) -> dict[str, Any]:
        csv_name = safe_csv_name(filename, fallback=f"{label}_data")
        if self.before_start is not None and not self.busy():
            self.before_start()
        machine = _CTRL.sub("", machine or "").strip()[:64]
        with self._lock:
            if self._st["state"] in ("calibrating", "waiting", "recording", "saving"):
                raise CollectBusy()
            self.dir.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(self.dir).free < self._min_free:
                raise StorageLow()
            argv = self._command(
                [
                    f"--label={label}",
                    f"--duration={duration_s}",
                    f"--filename={csv_name}",
                    f"--machine={machine}",
                    f"--dir={self.dir}",
                ]
            )
            self._st = {
                "state": "calibrating",
                "label": label,
                "filename": csv_name,
                "duration_s": duration_s,
                "message": None,
                "result": None,
            }
            self._recording_since = None
            self._waiting_since = None
            try:
                proc = subprocess.Popen(  # noqa: S603 - fixed argv list, no shell
                    argv,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    bufsize=1,
                )
            except OSError:
                self._st.update(state="error", message="internal")
                return dict(self._st)
            self._proc = proc
            threading.Thread(target=self._read, args=(proc,), daemon=True).start()
        return self.status()

    def record(self) -> dict[str, Any]:
        with self._lock:
            if self._st["state"] != "waiting" or self._proc is None or self._proc.stdin is None:
                raise CollectState()
            try:
                self._proc.stdin.write("record\n")
                self._proc.stdin.flush()
            except OSError:
                self._st.update(state="error", message="internal")
                return dict(self._st)
            self._waiting_since = None
        return self.status()

    def cancel(self) -> dict[str, Any]:
        with self._lock:
            if self._st["state"] not in ("calibrating", "waiting", "recording", "saving"):
                raise CollectState()
            self._kill_locked()
            self._st = self._idle()
            self._proc = None
        return self.status()

    def _kill_locked(self) -> None:
        proc = self._proc
        if proc is None:
            return
        try:
            proc.kill()
        except OSError:
            pass

    def _check_waiting_timeout(self) -> None:
        if (
            self._st["state"] == "waiting"
            and self._waiting_since is not None
            and self._mono() - self._waiting_since > self._wait_timeout
        ):
            self._kill_locked()
            self._st = self._idle()
            self._proc = None

    # ---- worker output ----
    def _read(self, proc: subprocess.Popen[str]) -> None:
        assert proc.stdout is not None
        finished = False
        for line in proc.stdout:
            if not line.startswith(PREFIX):
                continue
            try:
                msg = json.loads(line[len(PREFIX) :])
            except ValueError:
                continue
            with self._lock:
                if proc is not self._proc:
                    return  # cancelled or replaced
                finished = self._apply(msg) or finished
        code = proc.wait()
        with self._lock:
            if proc is not self._proc:
                return
            if not finished and self._st["state"] in ("calibrating", "waiting", "recording", "saving"):
                self._st.update(state="error", message="internal" if code != 3 else "cancelled")
            self._proc = None

    def _apply(self, msg: dict[str, Any]) -> bool:
        ev = msg.get("event")
        if ev == "state" and msg.get("state") in ("calibrating", "waiting", "recording", "saving"):
            self._st["state"] = msg["state"]
            if msg["state"] == "waiting":
                self._waiting_since = self._mono()
            if msg["state"] == "recording":
                self._recording_since = self._mono()
            return False
        if ev == "done":
            self._st.update(state="done", result=self._public(msg.get("result")))
            return True
        if ev == "error":
            code = msg.get("message")
            ok = code in ("sensor_unavailable", "calibration_failed", "quality_rejected", "cancelled")
            self._st.update(state="error", message=code if ok else "internal")
            return True
        return False

    # ---- files ----
    def _public(self, meta: dict[str, Any] | None) -> dict[str, Any] | None:
        if not meta:
            return None
        name = str(meta.get("file", ""))
        try:
            size = (self.dir / name).stat().st_size if FILE_RE.match(name) else 0
        except OSError:
            size = 0
        rms = meta.get("rms_mms")
        return {
            "filename": name,
            "sample_id": int(meta.get("sample_id", 0)),
            "label": str(meta.get("label", "")),
            "machine": meta.get("machine"),
            "duration_s": float(meta.get("duration_s", 0)),
            "rows": int(meta.get("rows", 0)),
            "size_bytes": size,
            "recorded_at": str(meta.get("recorded_at", "")),
            "clock_plausible": bool(meta.get("clock_plausible", False)),
            "rms_mms": rms if isinstance(rms, list) and len(rms) == 3 else None,
        }

    def recordings(self) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        if self.dir.is_dir():
            for meta_file in self.dir.glob("*.csv.meta.jsonl"):
                try:
                    lines = meta_file.read_text(encoding="utf-8").splitlines()
                except OSError:
                    continue
                for ln in lines:
                    try:
                        rec = self._public(json.loads(ln))
                    except (ValueError, TypeError):
                        continue
                    if rec and rec["filename"] == meta_file.name[: -len(".meta.jsonl")]:
                        items.append(rec)
        items.sort(key=lambda r: r["recorded_at"], reverse=True)
        counts: dict[str, int] = {}
        for r in items:
            counts[r["label"]] = counts.get(r["label"], 0) + 1
        return {"recordings": items[:MAX_RECORDINGS_LISTED], "counts": counts}

    def file_path(self, name: str) -> Path | None:
        if not FILE_RE.match(name) or name.startswith(".") or not name.lower().endswith(".csv"):
            return None
        path = self.dir / name
        if not path.is_file() or path.resolve().parent != self.dir.resolve():
            return None
        return path

    def has_recording(self, name: str, sample_id: int) -> bool:
        path = self.file_path(name)
        if path is None:
            return False
        return any(_sample_id(ln) == sample_id for ln in _read_lines(Path(str(path) + ".meta.jsonl")))

    def delete_recording(self, name: str, sample_id: int) -> bool:
        """Remove one recording from its CSV and sidecar; other recordings in the same file stay. Refused while
        recording (the worker appends to these files); the lock keeps a new recording from starting meanwhile."""
        with self._lock:
            if self._st["state"] in ("calibrating", "waiting", "recording", "saving"):
                raise CollectBusy()
            if not self.has_recording(name, sample_id):
                return False
            path = self.dir / name
            meta = Path(str(path) + ".meta.jsonl")
            kept = [ln for ln in _read_lines(meta) if _sample_id(ln) != sample_id]
            if not kept:
                path.unlink()
                meta.unlink()
                return True
            # Written beside the target and renamed over it, so a power cut never leaves half a file.
            tmp_csv = Path(str(path) + ".tmp")
            with (
                path.open(newline="", encoding="utf-8", errors="replace") as src,
                tmp_csv.open("w", newline="", encoding="utf-8") as dst,
            ):
                writer = csv.writer(dst)
                writer.writerows(r for r in csv.reader(src) if len(r) < 5 or r[4] != str(sample_id))
            os.replace(tmp_csv, path)
            tmp_meta = Path(str(meta) + ".tmp")
            tmp_meta.write_text("".join(ln + "\n" for ln in kept), encoding="utf-8")
            os.replace(tmp_meta, meta)
            return True

    def archive(self) -> BinaryIO:
        """Zip of every CSV and its .meta.jsonl in a spooled temp file (rewound). The caller closes it."""
        tmp = tempfile.SpooledTemporaryFile(max_size=32 * 1024 * 1024)  # noqa: SIM115 - returned to the caller
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            if self.dir.is_dir():
                for p in sorted(self.dir.iterdir()):
                    if (
                        p.is_file()
                        and FILE_RE.match(p.name)
                        and (p.name.endswith(".csv") or p.name.endswith(".meta.jsonl"))
                    ):
                        z.write(p, p.name)
        tmp.seek(0)
        return tmp  # type: ignore[return-value]
