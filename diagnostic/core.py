"""Orchestration des contrôles système et construction du rapport normalisé."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import platform
from typing import Any

from .metrics import METRIC_NAMES, collect_metrics
from .services import collect_services


def detect_os_version() -> str:
    """Retourne la version lisible de l'OS (ex. Ubuntu 24.04.1 LTS ou Windows 10)."""
    system = platform.system()
    if system == "Linux":
        os_release = Path("/etc/os-release")
        if os_release.is_file():
            fields: dict[str, str] = {}
            for line in os_release.read_text(encoding="utf-8", errors="ignore").splitlines():
                if "=" in line and not line.startswith("#"):
                    key, value = line.split("=", 1)
                    fields[key.strip()] = value.strip().strip('"')
            if "PRETTY_NAME" in fields:
                return fields["PRETTY_NAME"]
            if "NAME" in fields and "VERSION_ID" in fields:
                return f"{fields['NAME']} {fields['VERSION_ID']}"
    return f"{system} {platform.release()} ({platform.version()})"


def evaluate_threshold(value: float, warn: float, crit: float) -> str:
    """Évalue un pourcentage par rapport aux seuils WARNING et CRITICAL."""
    if value >= crit:
        return "critical"
    if value >= warn:
        return "warning"
    return "ok"


def compute_exit_code(status: str) -> int:
    """Convertit un état global en code retour supervision (0=OK, 1=WARN, 2=CRIT, 3=UNKNOWN)."""
    mapping = {
        "ok": 0,
        "warning": 1,
        "degraded": 1,
        "critical": 2,
        "error": 2,
        "unknown": 3,
    }
    return mapping.get(status.casefold(), 3)


def collect_report(
    metrics: list[str] | None = None,
    include_services: bool = True,
    timeout: float = 10.0,
    interval: float = 0.1,
    thresholds: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Exécute les contrôles locaux demandés et retourne un rapport JSON-ready."""
    metric_names = list(METRIC_NAMES if metrics is None else metrics)
    checks: list[dict[str, Any]] = []

    if include_services:
        try:
            service_data = collect_services(timeout)
            checks.append(
                {
                    "name": "services",
                    "status": "ok",
                    "value": service_data,
                    "unit": None,
                    "error": None,
                }
            )
        except (OSError, RuntimeError, ValueError) as exc:
            checks.append(
                {
                    "name": "services",
                    "status": "error",
                    "value": None,
                    "unit": None,
                    "error": str(exc),
                }
            )

    metric_checks = collect_metrics(metric_names, interval)
    if thresholds:
        for check in metric_checks:
            if check["status"] != "ok":
                continue
            name = check["name"]
            val = check["value"]
            percent: float | None = None
            if name == "cpu" and isinstance(val, (int, float)):
                percent = float(val)
                warn = float(thresholds.get("cpu_warn", 80.0))
                crit = float(thresholds.get("cpu_crit", 95.0))
            elif name == "memory" and isinstance(val, dict):
                percent = float(val.get("used_percent", 0.0))
                warn = float(thresholds.get("memory_warn", 80.0))
                crit = float(thresholds.get("memory_crit", 95.0))
            elif name == "disk" and isinstance(val, dict):
                percent = float(val.get("used_percent", 0.0))
                warn = float(thresholds.get("disk_warn", 80.0))
                crit = float(thresholds.get("disk_crit", 90.0))
            if percent is not None:
                level = evaluate_threshold(percent, warn, crit)
                if level != "ok":
                    check["status"] = level
                    check["error"] = (
                        f"Seuil {level.upper()} dépassé ({percent}% >= {crit if level == 'critical' else warn}%)"
                    )

    checks.extend(metric_checks)

    statuses = [check["status"] for check in checks]
    failed = sum(s == "error" for s in statuses)
    has_critical = any(s == "critical" for s in statuses)
    has_warning = any(s == "warning" for s in statuses)

    if not checks:
        status = "error"
    elif failed == len(checks):
        status = "error"
    elif has_critical:
        status = "critical"
    elif failed > 0:
        status = "degraded"
    elif has_warning:
        status = "warning"
    else:
        status = "ok"

    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {
        "schema_version": "1.0",
        "generated_at": generated_at.replace("+00:00", "Z"),
        "status": status,
        "exit_code": compute_exit_code(status),
        "host": {
            "hostname": platform.node(),
            "os": platform.system(),
            "os_version": detect_os_version(),
            "release": platform.release(),
            "architecture": platform.machine(),
        },
        "checks": checks,
    }
