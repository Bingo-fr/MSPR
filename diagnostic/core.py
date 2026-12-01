"""Orchestration des contrôles système et construction du rapport normalisé."""

from __future__ import annotations

from datetime import datetime, timezone
import platform
from typing import Any

from .metrics import METRIC_NAMES, collect_metrics
from .services import collect_services


def collect_report(
    metrics: list[str] | None = None,
    include_services: bool = True,
    timeout: float = 10.0,
    interval: float = 0.1,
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

    checks.extend(collect_metrics(metric_names, interval))
    failed = sum(check["status"] == "error" for check in checks)
    if failed == 0 and checks:
        status = "ok"
    elif failed == len(checks):
        status = "error"
    else:
        status = "degraded"

    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return {
        "schema_version": "1.0",
        "generated_at": generated_at.replace("+00:00", "Z"),
        "status": status,
        "host": {
            "hostname": platform.node(),
            "os": platform.system(),
            "release": platform.release(),
            "architecture": platform.machine(),
        },
        "checks": checks,
    }
