"""Collecte des services du système local, sans interrogation distante."""

from __future__ import annotations

import platform
import re
import subprocess


def _run(command: list[str], timeout: float) -> str:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError(f"Commande introuvable : {command[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"Délai dépassé pour la commande {command[0]}") from exc

    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip()
        raise RuntimeError(detail or f"La commande {command[0]} a échoué.")
    return completed.stdout


def _parse_windows_services(output: str) -> list[dict[str, str]]:
    services: list[dict[str, str]] = []
    current: dict[str, str] | None = None

    for line in output.splitlines():
        name_match = re.match(r"\s*SERVICE_NAME\s*:\s*(.+)", line, re.IGNORECASE)
        state_match = re.match(r"\s*STATE\s*:\s*\d+\s+([A-Z_]+)", line, re.IGNORECASE)
        if name_match:
            if current is not None:
                services.append(current)
            current = {"name": name_match.group(1).strip(), "state": "unknown"}
        elif current is not None and state_match:
            current["state"] = state_match.group(1).casefold()

    if current is not None:
        services.append(current)
    return services


def _parse_linux_services(output: str) -> list[dict[str, str]]:
    services = []
    for line in output.splitlines():
        fields = line.split(None, 4)
        if len(fields) >= 4:
            services.append(
                {
                    "name": fields[0],
                    "state": fields[2].casefold(),
                    "substate": fields[3].casefold(),
                }
            )
    return services


def _summarize(services: list[dict[str, str]]) -> dict[str, object]:
    if not services:
        raise RuntimeError("Aucun service local n'a pu être lu.")

    running = sum(
        item["state"] == "running"
        or (item["state"] == "active" and item.get("substate") == "running")
        for item in services
    )
    stopped = sum(item["state"] in {"stopped", "inactive"} for item in services)
    return {
        "total": len(services),
        "running": running,
        "stopped": stopped,
        "other": len(services) - running - stopped,
        "items": services,
    }


def collect_services(timeout: float = 10.0) -> dict[str, object]:
    """Retourne les services locaux; les erreurs sont remontées explicitement."""
    if timeout <= 0:
        raise ValueError("Le délai des services doit être supérieur à zéro.")

    system = platform.system()
    if system == "Windows":
        output = _run(["sc.exe", "query", "state=", "all"], timeout)
        services = _parse_windows_services(output)
    elif system == "Linux":
        output = _run(
            [
                "systemctl",
                "list-units",
                "--type=service",
                "--all",
                "--no-pager",
                "--plain",
                "--no-legend",
            ],
            timeout,
        )
        services = _parse_linux_services(output)
    else:
        raise RuntimeError(f"L'inventaire des services n'est pas pris en charge sur {system}.")

    return _summarize(services)
