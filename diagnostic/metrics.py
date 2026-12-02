"""Métriques système locales avec erreurs explicites par métrique."""

from __future__ import annotations

import ctypes
import os
import platform
import shutil
import time
from pathlib import Path
from typing import Any, Callable


METRIC_NAMES = ("cpu", "memory", "disk", "uptime")


def _linux_cpu_times() -> tuple[int, int]:
    with Path("/proc/stat").open(encoding="ascii") as source:
        fields = source.readline().split()
    if not fields or fields[0] != "cpu" or len(fields) < 5:
        raise RuntimeError("Données CPU indisponibles dans /proc/stat.")
    values = [int(value) for value in fields[1:]]
    return sum(values[:8]), values[3] + (values[4] if len(values) > 4 else 0)


def _windows_filetime_value(value: Any) -> int:
    return (value.dwHighDateTime << 32) | value.dwLowDateTime


def _windows_cpu_percent(interval: float) -> float:
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    get_times = kernel32.GetSystemTimes
    get_times.argtypes = [ctypes.POINTER(wintypes.FILETIME)] * 3
    get_times.restype = wintypes.BOOL

    def read_times() -> tuple[int, int, int]:
        idle, kernel, user = wintypes.FILETIME(), wintypes.FILETIME(), wintypes.FILETIME()
        if not get_times(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            raise ctypes.WinError(ctypes.get_last_error())
        return (
            _windows_filetime_value(idle),
            _windows_filetime_value(kernel),
            _windows_filetime_value(user),
        )

    before = read_times()
    time.sleep(interval)
    after = read_times()
    idle_delta = after[0] - before[0]
    total_delta = (after[1] - before[1]) + (after[2] - before[2])
    if total_delta <= 0:
        raise RuntimeError("Échantillon CPU invalide.")
    return round(max(0.0, min(100.0, 100.0 * (1 - idle_delta / total_delta))), 1)


def _cpu_percent(interval: float) -> tuple[float, str]:
    system = platform.system()
    if system == "Windows":
        return _windows_cpu_percent(interval), "percent"
    if system != "Linux":
        raise RuntimeError(f"La mesure CPU n'est pas prise en charge sur {system}.")

    before_total, before_idle = _linux_cpu_times()
    time.sleep(interval)
    after_total, after_idle = _linux_cpu_times()
    total_delta = after_total - before_total
    if total_delta <= 0:
        raise RuntimeError("Échantillon CPU invalide.")
    percent = 100.0 * (1 - (after_idle - before_idle) / total_delta)
    return round(max(0.0, min(100.0, percent)), 1), "percent"


def _linux_memory() -> tuple[dict[str, int | float], str]:
    values: dict[str, int] = {}
    with Path("/proc/meminfo").open(encoding="ascii") as source:
        for line in source:
            name, raw_value = line.split(":", 1)
            fields = raw_value.split()
            if fields:
                values[name] = int(fields[0]) * 1024
    total = values.get("MemTotal", 0)
    available = values.get("MemAvailable", 0)
    if total <= 0 or available < 0 or available > total:
        raise RuntimeError("Données mémoire indisponibles ou invalides dans /proc/meminfo.")
    used = total - available
    return {
        "total_bytes": total,
        "used_bytes": used,
        "available_bytes": available,
        "used_percent": round(100.0 * used / total, 1),
    }, "bytes"


def _windows_memory() -> tuple[dict[str, int | float], str]:
    from ctypes import wintypes

    class MemoryStatus(ctypes.Structure):
        _fields_ = [
            ("dwLength", wintypes.DWORD),
            ("dwMemoryLoad", wintypes.DWORD),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    status = MemoryStatus()
    status.dwLength = ctypes.sizeof(status)
    if not kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        raise ctypes.WinError(ctypes.get_last_error())
    total = int(status.ullTotalPhys)
    available = int(status.ullAvailPhys)
    used = total - available
    return {
        "total_bytes": total,
        "used_bytes": used,
        "available_bytes": available,
        "used_percent": round(100.0 * used / total, 1) if total else 0.0,
    }, "bytes"


def _memory() -> tuple[dict[str, int | float], str]:
    system = platform.system()
    if system == "Linux":
        return _linux_memory()
    if system == "Windows":
        return _windows_memory()
    raise RuntimeError(f"La mesure mémoire n'est pas prise en charge sur {system}.")


def _disk() -> tuple[dict[str, int | float], str]:
    if platform.system() == "Windows":
        root = Path(os.environ.get("SystemDrive", "C:") + "\\")
    else:
        root = Path("/")
    usage = shutil.disk_usage(root)
    return {
        "total_bytes": usage.total,
        "used_bytes": usage.used,
        "available_bytes": usage.free,
        "used_percent": round(100.0 * usage.used / usage.total, 1) if usage.total else 0.0,
    }, "bytes"


def _uptime() -> tuple[float, str]:
    system = platform.system()
    if system == "Windows":
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        get_ticks = kernel32.GetTickCount64
        get_ticks.restype = ctypes.c_ulonglong
        return round(get_ticks() / 1000.0, 1), "seconds"
    if system == "Linux":
        with Path("/proc/uptime").open(encoding="ascii") as source:
            value = float(source.readline().split()[0])
        return round(value, 1), "seconds"
    raise RuntimeError(f"La mesure de disponibilité n'est pas prise en charge sur {system}.")


def collect_metrics(names: list[str], interval: float = 0.1) -> list[dict[str, object]]:
    """Lit les métriques demandées; chaque échec est conservé dans le résultat."""
    if interval <= 0 or interval > 10:
        raise ValueError("L'intervalle CPU doit être supérieur à 0 et inférieur ou égal à 10 secondes.")
    unknown = sorted(set(names) - set(METRIC_NAMES))
    if unknown:
        raise ValueError(f"Métrique(s) inconnue(s) : {', '.join(unknown)}")

    collectors: dict[str, Callable[[], tuple[Any, str]]] = {
        "cpu": lambda: _cpu_percent(interval),
        "memory": _memory,
        "disk": _disk,
        "uptime": _uptime,
    }
    results = []
    for name in dict.fromkeys(names):
        try:
            value, unit = collectors[name]()
            results.append(
                {"name": name, "status": "ok", "value": value, "unit": unit, "error": None}
            )
        except (OSError, RuntimeError, ValueError) as exc:
            results.append(
                {"name": name, "status": "error", "value": None, "unit": None, "error": str(exc)}
            )
    return results
