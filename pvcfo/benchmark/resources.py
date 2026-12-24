"""Lightweight host resource sampling for the local-only benchmark.

The sampling is intentionally dependency-free and reads ``/proc`` on Linux.
It records *host* CPU utilization and memory pressure plus the resident set of
Ollama server processes, because local-LLM latency on a shared CPU-only host
is dominated by contention from other jobs.  Values are diagnostic and must
be interpreted together with the recorded host load.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

OLLAMA_COMMS = {"ollama", "llama-server"}


def _read_cpu_times() -> tuple[int, int] | None:
    try:
        first = Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0]
    except OSError:
        return None
    parts = first.split()
    if len(parts) < 5 or parts[0] != "cpu":
        return None
    values = [int(item) for item in parts[1:]]
    idle = values[3] + (values[4] if len(values) > 4 else 0)
    total = sum(values)
    return total, idle


def _read_mem_used_mb() -> float | None:
    try:
        lines = Path("/proc/meminfo").read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    info: dict[str, int] = {}
    for line in lines:
        key, _, rest = line.partition(":")
        pieces = rest.split()
        if pieces:
            try:
                info[key] = int(pieces[0])
            except ValueError:
                continue
    total = info.get("MemTotal")
    available = info.get("MemAvailable")
    if total is None or available is None:
        return None
    return round(max(0, total - available) / 1024.0, 2)


def _process_rss_mb(pid: int) -> tuple[str, float] | None:
    try:
        comm = Path(f"/proc/{pid}/comm").read_text(encoding="utf-8").strip()
        status = Path(f"/proc/{pid}/status").read_text(encoding="utf-8")
    except OSError:
        return None
    for line in status.splitlines():
        if line.startswith("VmRSS:"):
            try:
                return comm, float(line.split()[1]) / 1024.0
            except (IndexError, ValueError):
                return None
    return None


def _child_pids(pid: int) -> set[int]:
    children: set[int] = set()
    try:
        tasks = Path(f"/proc/{pid}/task").iterdir()
    except OSError:
        return children
    for task in tasks:
        try:
            text = (task / "children").read_text(encoding="utf-8")
        except OSError:
            continue
        for item in text.split():
            try:
                child = int(item)
            except ValueError:
                continue
            children.add(child)
            children.update(_child_pids(child))
    return children


def ollama_rss_mb(owner_pid: int | None = None) -> float:
    """RSS of the dedicated Ollama process tree, or of all Ollama processes."""

    pids: set[int] = set()
    if owner_pid:
        pids.add(owner_pid)
        pids.update(_child_pids(owner_pid))
    total = 0.0
    try:
        proc_entries = list(Path("/proc").iterdir())
    except OSError:
        return 0.0
    for entry in proc_entries:
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pids and pid not in pids:
            continue
        info = _process_rss_mb(pid)
        if info is None:
            continue
        comm, rss = info
        if pids or comm in OLLAMA_COMMS:
            total += rss
    return round(total, 2)


@dataclass
class ResourceSampler:
    """Sample CPU and memory while a local model call is running."""

    interval_seconds: float = 1.0
    owner_pid: int | None = None
    samples: list[dict[str, Any]] = field(default_factory=list)
    _stop: threading.Event = field(default_factory=threading.Event)
    _thread: threading.Thread | None = None
    _started: float = 0.0
    _previous: tuple[int, int] | None = None
    _initial_mem: float | None = None
    _last_error: str | None = None

    def _sample(self) -> None:
        cpu = _read_cpu_times()
        cpu_pct: float | None = None
        if cpu is not None and self._previous is not None:
            delta_total = cpu[0] - self._previous[0]
            delta_idle = cpu[1] - self._previous[1]
            if delta_total > 0:
                cpu_pct = round(max(0.0, min(100.0, (1.0 - delta_idle / delta_total) * 100.0)), 2)
        if cpu is not None:
            self._previous = cpu
        self.samples.append(
            {
                "ts": round(time.time(), 3),
                "system_cpu_pct": cpu_pct,
                "system_mem_used_mb": _read_mem_used_mb(),
                "ollama_rss_mb": ollama_rss_mb(self.owner_pid),
            }
        )

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._sample()
            except Exception as exc:  # noqa: BLE001 - sampling must never fail the call
                self._last_error = f"{type(exc).__name__}: {exc}"
            if self._stop.wait(self.interval_seconds):
                break

    def __enter__(self) -> ResourceSampler:
        self._started = time.perf_counter()
        self._previous = _read_cpu_times()
        self._initial_mem = _read_mem_used_mb()
        self._thread = threading.Thread(target=self._loop, name="arm-e-resource-sampler", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=max(1.0, self.interval_seconds * 2))
        if self._previous is not None:
            # One final sample gives a better average for short calls.
            try:
                self._sample()
            except Exception as exc:  # noqa: BLE001
                self._last_error = f"{type(exc).__name__}: {exc}"

    def summary(self) -> dict[str, Any]:
        cpu_values = [
            float(item["system_cpu_pct"])
            for item in self.samples
            if item.get("system_cpu_pct") is not None
        ]
        rss_values = [
            float(item["ollama_rss_mb"])
            for item in self.samples
            if item.get("ollama_rss_mb") is not None
        ]
        mem_values = [
            float(item["system_mem_used_mb"])
            for item in self.samples
            if item.get("system_mem_used_mb") is not None
        ]
        return {
            "duration_s": round(time.perf_counter() - self._started, 3),
            "sample_count": len(self.samples),
            "cpu_utilization_pct_avg": round(sum(cpu_values) / len(cpu_values), 2)
            if cpu_values
            else None,
            "cpu_utilization_pct_max": round(max(cpu_values), 2) if cpu_values else None,
            "mem_peak_mb": round(max(rss_values), 2) if rss_values else None,
            "ollama_rss_peak_mb": round(max(rss_values), 2) if rss_values else None,
            "system_mem_used_peak_mb": round(max(mem_values), 2) if mem_values else None,
            "initial_system_mem_used_mb": self._initial_mem,
            "sampler_error": self._last_error,
            "cpu_source": "/proc/stat host-wide delta",
            "note": (
                "Host-wide CPU includes concurrent agents; mem_peak_mb is the peak RSS of "
                "Ollama server processes (the dedicated instance when owner_pid is known)."
            ),
        }


def sample_process_owner(port: int) -> int | None:
    """Best-effort lookup of the PID listening on a loopback TCP port."""

    try:
        import psutil  # type: ignore[import-not-found]
    except Exception:  # noqa: BLE001 - optional dependency
        return None
    try:
        for connection in psutil.net_connections(kind="tcp"):
            address = getattr(connection, "laddr", None)
            local_port = getattr(address, "port", None)
            if local_port is None and isinstance(address, tuple) and len(address) >= 2:
                local_port = address[1]
            if local_port != port or connection.status != "LISTEN" or not connection.pid:
                continue
            return int(connection.pid)
    except Exception:  # noqa: BLE001
        return None
    return None


__all__ = ["OLLAMA_COMMS", "ResourceSampler", "ollama_rss_mb", "sample_process_owner"]
