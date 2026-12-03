"""Gestion centralisée de la configuration, des variables .env et des codes retour."""

from __future__ import annotations

import copy
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Codes retour normalisés pour intégration supervision (Nagios / Zabbix / Centreon)
EXIT_OK = 0
EXIT_WARNING = 1
EXIT_CRITICAL = 2
EXIT_UNKNOWN = 3

DEFAULT_CONFIG: dict[str, Any] = {
    "company": "NordTransit Logistics (NTL)",
    "environment": "lab-esxi",
    "ad_dns": {
        "domain": "NordTransit.lan",
        "dc_host": "192.168.10.10",
        "ports": [53, 88, 389, 445],
        "critical_services": ["NTDS", "DNS", "Netlogon", "Kdc"],
    },
    "windows": {
        "host": "192.168.10.10",
        "winrm_port": 5985,
        "use_ssl": False,
        "transport": "ntlm",
        "user": "NordTransit\\svc_ntl_monitor",
    },
    "ubuntu": {
        "host": "192.168.10.21",
        "ssh_port": 22,
        "user": "user",
        "critical_services": ["mariadb", "ssh"],
    },
    "mysql": {
        "host": "192.168.10.21",
        "port": 3306,
        "database": "wms",
        "user": "ntl_backup",
        "diag_user": "ntl_diag",
        "connect_timeout": 5,
    },
    "thresholds": {
        "cpu_warn": 80.0,
        "cpu_crit": 95.0,
        "memory_warn": 80.0,
        "memory_crit": 95.0,
        "disk_warn": 80.0,
        "disk_crit": 90.0,
    },
    "backup": {
        "output_dir": "backups",
        "compress": True,
        "csv_delimiter": ";",
    },
    "audit": {
        "default_cidr": "192.168.10.0/24",
        "inventory_csv": "data/inventaire_ntl.csv",
        "offline_catalog": "data/eol_catalog.json",
    },
    "output_dir": "outputs",
}


def load_dotenv_file(dotenv_path: Path | None = None, override: bool = False) -> dict[str, str]:
    """Charge un fichier .env simple (KEY=VALUE) sans dépendance tierce."""
    path = dotenv_path or Path(".env")
    loaded: dict[str, str] = {}
    if not path.is_file():
        return loaded

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if key:
            loaded[key] = value
            if override or key not in os.environ:
                os.environ[key] = value
    return loaded


def _deep_merge(base: dict[str, Any], updates: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _env_str(name: str, default: str) -> str:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw in (None, ""):
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"Variable d'environnement {name} invalide (entier attendu) : {raw!r}") from exc


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw in (None, ""):
        return default
    try:
        return float(raw)
    except ValueError as exc:
        raise ValueError(f"Variable d'environnement {name} invalide (nombre attendu) : {raw!r}") from exc


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw in (None, ""):
        return default
    return raw.strip().casefold() in {"1", "true", "yes", "on", "oui"}


def load_config(
    config_path: Path | None = None,
    dotenv_path: Path | None = None,
) -> dict[str, Any]:
    """Charge la configuration par défaut, le JSON externe puis les variables d'environnement.

    Les mots de passe ne sont jamais stockés dans le fichier de configuration exemple
    et sont lus uniquement depuis l'environnement (.env ou variables système).
    """
    load_dotenv_file(dotenv_path)

    cfg = copy.deepcopy(DEFAULT_CONFIG)
    chosen_path: Path | None = config_path
    if chosen_path is None:
        env_cfg = os.environ.get("NTL_CONFIG_FILE")
        if env_cfg and Path(env_cfg).is_file():
            chosen_path = Path(env_cfg)
        elif Path("config/config.json").is_file():
            chosen_path = Path("config/config.json")
        elif Path("config/config.example.json").is_file():
            chosen_path = Path("config/config.example.json")

    if chosen_path is not None and chosen_path.is_file():
        loaded = json.loads(chosen_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError(f"Le fichier de configuration {chosen_path} doit contenir un objet JSON.")
        cfg = _deep_merge(cfg, loaded)

    # Surcharges par variables d'environnement (prioritaires sur le fichier JSON)
    cfg["ad_dns"]["domain"] = _env_str("NTL_AD_DOMAIN", cfg["ad_dns"]["domain"])
    cfg["ad_dns"]["dc_host"] = _env_str("NTL_DC01_HOST", cfg["ad_dns"]["dc_host"])

    cfg["windows"]["host"] = _env_str("NTL_DC01_HOST", cfg["windows"]["host"])
    cfg["windows"]["winrm_port"] = _env_int("NTL_WINRM_PORT", int(cfg["windows"]["winrm_port"]))
    cfg["windows"]["use_ssl"] = _env_bool("NTL_WINRM_USE_SSL", bool(cfg["windows"]["use_ssl"]))
    cfg["windows"]["user"] = _env_str("NTL_WINRM_USER", cfg["windows"]["user"])
    cfg["windows"]["password"] = os.environ.get("NTL_WINRM_PASSWORD", "")

    cfg["ubuntu"]["host"] = _env_str("NTL_UBUNTU_HOST", cfg["ubuntu"]["host"])
    cfg["ubuntu"]["ssh_port"] = _env_int("NTL_SSH_PORT", int(cfg["ubuntu"]["ssh_port"]))
    cfg["ubuntu"]["user"] = _env_str("NTL_SSH_USER", cfg["ubuntu"]["user"])
    cfg["ubuntu"]["password"] = os.environ.get("NTL_SSH_PASSWORD", "")
    cfg["ubuntu"]["key_path"] = os.environ.get("NTL_SSH_KEY_PATH", "")

    cfg["mysql"]["host"] = _env_str("NTL_MYSQL_HOST", _env_str("NTL_DB_HOST", cfg["mysql"]["host"]))
    cfg["mysql"]["port"] = _env_int("NTL_MYSQL_PORT", _env_int("NTL_DB_PORT", int(cfg["mysql"]["port"])))
    cfg["mysql"]["database"] = _env_str("NTL_MYSQL_DATABASE", _env_str("NTL_DB_NAME", cfg["mysql"]["database"]))
    cfg["mysql"]["user"] = _env_str(
        "NTL_DB_BACKUP_USER",
        _env_str("NTL_MYSQL_USER", _env_str("NTL_DB_USER", cfg["mysql"]["user"])),
    )
    cfg["mysql"]["password"] = (
        os.environ.get("NTL_DB_BACKUP_PASSWORD")
        or os.environ.get("NTL_MYSQL_PASSWORD")
        or os.environ.get("NTL_DB_PASSWORD", "")
    )
    cfg["mysql"]["diag_user"] = _env_str("NTL_DB_DIAG_USER", cfg["mysql"].get("diag_user", "ntl_diag"))
    cfg["mysql"]["diag_password"] = os.environ.get("NTL_DB_DIAG_PASSWORD", "")

    cfg["thresholds"]["cpu_warn"] = _env_float("NTL_WARN_CPU", float(cfg["thresholds"]["cpu_warn"]))
    cfg["thresholds"]["cpu_crit"] = _env_float("NTL_CRIT_CPU", float(cfg["thresholds"]["cpu_crit"]))
    cfg["thresholds"]["memory_warn"] = _env_float("NTL_WARN_RAM", float(cfg["thresholds"]["memory_warn"]))
    cfg["thresholds"]["memory_crit"] = _env_float("NTL_CRIT_RAM", float(cfg["thresholds"]["memory_crit"]))
    cfg["thresholds"]["disk_warn"] = _env_float("NTL_WARN_DISK", float(cfg["thresholds"]["disk_warn"]))
    cfg["thresholds"]["disk_crit"] = _env_float("NTL_CRIT_DISK", float(cfg["thresholds"]["disk_crit"]))

    cfg["backup"]["output_dir"] = _env_str("NTL_BACKUP_DIR", cfg["backup"]["output_dir"])
    cfg["output_dir"] = _env_str("NTL_OUTPUT_DIR", cfg["output_dir"])
    cfg["audit"]["default_cidr"] = _env_str("NTL_AUDIT_CIDR", cfg["audit"]["default_cidr"])
    cfg["audit"]["inventory_csv"] = _env_str("NTL_AUDIT_INVENTORY", cfg["audit"]["inventory_csv"])
    return cfg


def timestamped_path(directory: str | Path, prefix: str, extension: str) -> Path:
    """Construit un chemin horodaté UTC (ex. outputs/diagnostic_20261202_140500.json)."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    ext = extension if extension.startswith(".") else f".{extension}"
    out_dir = Path(directory)
    out_dir.mkdir(parents=True, exist_ok=True)
    return out_dir / f"{prefix}_{stamp}{ext}"
