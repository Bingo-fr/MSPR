#!/usr/bin/env python3
"""Sondes JSON Zabbix Agent 2 pour NTL-SysToolbox (NordTransit Logistics).

Ce module expose des commandes rapides, sans secret en argument CLI et renvoyant
toujours un objet JSON sur une seule ligne exploitable par Zabbix (items maîtres
et items dépendants JSONPath) :
- diagnostic-local  : santé locale (CPU, RAM, Disque, Uptime, Services) + seuils
- diagnostic-remote : santé distante AD/DNS (DC01), MySQL (WMS-DB), WinRM, SSH
- audit-eol         : synthèse d'obsolescence du parc NTL (catalogue hors-ligne)
- backup-status     : fraîcheur (< 24h), taille et intégrité SHA-256 du dernier dump WMS
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import audit_obsolescence  # noqa: E402
from diagnostic.core import collect_report, compute_exit_code  # noqa: E402
from diagnostic.remote import run_remote_diagnostic  # noqa: E402
from ntl_toolbox.config import load_config  # noqa: E402


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _sha256_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def probe_diagnostic_local(config_path: Path | None = None) -> dict[str, Any]:
    """Exécute le diagnostic local avec seuils et aplatit les métriques clés pour JSONPath."""
    cfg = load_config(config_path)
    report = collect_report(
        include_services=True,
        timeout=8.0,
        interval=0.1,
        thresholds=cfg.get("thresholds"),
    )
    flat: dict[str, Any] = {
        "cpu_percent": 0.0,
        "memory_used_percent": 0.0,
        "disk_used_percent": 0.0,
        "disk_available_bytes": 0,
        "uptime_seconds": 0.0,
        "services_total": 0,
        "services_running": 0,
        "services_stopped": 0,
    }
    for check in report.get("checks", []):
        name = check.get("name")
        val = check.get("value")
        if name == "cpu" and isinstance(val, (int, float)):
            flat["cpu_percent"] = round(float(val), 2)
        elif name == "memory" and isinstance(val, dict):
            flat["memory_used_percent"] = round(float(val.get("used_percent", 0.0)), 2)
        elif name == "disk" and isinstance(val, dict):
            flat["disk_used_percent"] = round(float(val.get("used_percent", 0.0)), 2)
            flat["disk_available_bytes"] = int(val.get("available_bytes", 0))
        elif name == "uptime" and isinstance(val, (int, float)):
            flat["uptime_seconds"] = round(float(val), 1)
        elif name == "services" and isinstance(val, dict):
            flat["services_total"] = int(val.get("total", 0))
            flat["services_running"] = int(val.get("running", 0))
            flat["services_stopped"] = int(val.get("stopped", 0))

    # Retire la liste complète des services unitaires pour alléger la charge utile Zabbix
    compact_checks = []
    for check in report.get("checks", []):
        if check.get("name") == "services" and isinstance(check.get("value"), dict):
            svc_copy = {k: v for k, v in check["value"].items() if k != "items"}
            compact_checks.append({**check, "value": svc_copy})
        else:
            compact_checks.append(check)

    report["checks"] = compact_checks
    report["metrics_flat"] = flat
    return report


def probe_diagnostic_remote(target: str, config_path: Path | None = None) -> dict[str, Any]:
    """Exécute un contrôle distant ciblé (ad-dns, mysql, windows, ubuntu ou all)."""
    cfg = load_config(config_path)
    targets = ["ad-dns", "mysql", "windows", "ubuntu"] if target == "all" else [target]
    report = run_remote_diagnostic(cfg, targets=targets, timeout=4.0)
    return {
        "schema_version": report.get("schema_version", "1.0"),
        "generated_at": report.get("generated_at", _utc_now_iso()),
        "target": target,
        "status": report.get("status", "unknown"),
        "exit_code": int(report.get("exit_code", compute_exit_code(str(report.get("status", "unknown"))))),
        "checks": report.get("checks", []),
    }


def probe_audit_eol(
    config_path: Path | None = None,
    inventory_override: Path | None = None,
    catalog_override: Path | None = None,
) -> dict[str, Any]:
    """Évalue l'obsolescence du parc NTL en mode hors-ligne déterministe pour Zabbix."""
    cfg = load_config(config_path)
    audit_cfg = cfg.get("audit", {})

    inv_rel = inventory_override or Path(audit_cfg.get("inventory_csv", "data/inventaire_ntl.csv"))
    cat_rel = catalog_override or Path(audit_cfg.get("offline_catalog", "data/eol_catalog.json"))
    inv_path = inv_rel if inv_rel.is_absolute() else (REPO_ROOT / inv_rel)
    cat_path = cat_rel if cat_rel.is_absolute() else (REPO_ROOT / cat_rel)

    inventory = audit_obsolescence.load_inventory(inv_path)
    rows = audit_obsolescence.create_report(
        inventory,
        offline=True,
        catalog_path=cat_path,
    )
    summary_doc = audit_obsolescence.summarize_report(rows)
    obsolete_hosts = [
        f"{r.get('hostname') or r.get('ip')} ({r.get('os')} {r.get('version')})"
        for r in rows
        if r.get("status") == "Obsolète"
    ]
    return {
        "schema_version": summary_doc["schema_version"],
        "generated_at": summary_doc["generated_at"],
        "module": "audit_obsolescence",
        "status": summary_doc["status"],
        "exit_code": int(summary_doc["exit_code"]),
        "summary": summary_doc["summary"],
        "obsolete_hosts": obsolete_hosts,
    }


def probe_backup_status(
    config_path: Path | None = None,
    backup_dir_override: Path | None = None,
    max_age_hours: float = 24.0,
) -> dict[str, Any]:
    """Contrôle la présence, l'âge (< max_age_hours) et l'empreinte SHA-256 du dernier dump WMS."""
    cfg = load_config(config_path)
    raw_dir = backup_dir_override or Path(cfg.get("backup", {}).get("output_dir", "backups"))
    backup_dir = raw_dir if raw_dir.is_absolute() else (REPO_ROOT / raw_dir)

    candidates: list[Path] = []
    if backup_dir.is_dir():
        for pattern in ("*.sql.gz", "*.sql"):
            candidates.extend(p for p in backup_dir.glob(pattern) if p.is_file())

    if not candidates:
        return {
            "schema_version": "1.0",
            "generated_at": _utc_now_iso(),
            "module": "wms_backup_status",
            "status": "critical",
            "exit_code": 2,
            "backup_found": 0,
            "latest_file": "",
            "size_bytes": 0,
            "age_hours": -1.0,
            "sha256_valid": 0,
            "message": f"Aucune sauvegarde SQL WMS trouvée dans {backup_dir}",
        }

    latest = max(candidates, key=lambda p: p.stat().st_mtime)
    stat = latest.stat()
    now_ts = datetime.now(timezone.utc).timestamp()
    age_hours = round(max(0.0, (now_ts - stat.st_mtime) / 3600.0), 2)
    size_bytes = int(stat.st_size)

    sha_candidates = [Path(f"{latest}.sha256"), latest.with_suffix(latest.suffix + ".sha256")]
    sha_file = next((p for p in sha_candidates if p.is_file()), None)
    sha256_valid = 0
    sha_note = "Fichier .sha256 absent"
    if sha_file is not None:
        raw_sha = sha_file.read_text(encoding="utf-8", errors="ignore").strip().split()
        expected = raw_sha[0].casefold() if raw_sha else ""
        actual = _sha256_digest(latest).casefold()
        if expected and expected == actual:
            sha256_valid = 1
            sha_note = "Empreinte SHA-256 vérifiée"
        else:
            sha_note = "Empreinte SHA-256 invalide (corruption détectée)"

    if size_bytes <= 0 or sha256_valid == 0:
        status = "critical"
        exit_code = 2
    elif age_hours > max_age_hours:
        status = "warning"
        exit_code = 1
    else:
        status = "ok"
        exit_code = 0

    return {
        "schema_version": "1.0",
        "generated_at": _utc_now_iso(),
        "module": "wms_backup_status",
        "status": status,
        "exit_code": exit_code,
        "backup_found": 1,
        "latest_file": latest.name,
        "size_bytes": size_bytes,
        "age_hours": age_hours,
        "sha256_valid": sha256_valid,
        "message": f"{latest.name} ({size_bytes} octets, {age_hours}h) — {sha_note}",
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Sondes JSON NTL-SysToolbox pour Zabbix Agent 2."
    )
    parser.add_argument("--config", type=Path, default=None, help="Chemin optionnel vers config.json")
    sub = parser.add_subparsers(dest="probe", required=True)

    sub.add_parser("diagnostic-local", help="Diagnostic système local JSON")

    rem = sub.add_parser("diagnostic-remote", help="Diagnostic distant JSON")
    rem.add_argument(
        "--target",
        choices=("ad-dns", "mysql", "windows", "ubuntu", "all"),
        required=True,
    )

    eol = sub.add_parser("audit-eol", help="Audit d'obsolescence hors-ligne JSON")
    eol.add_argument("--inventory", type=Path, default=None)
    eol.add_argument("--catalog", type=Path, default=None)

    bkp = sub.add_parser("backup-status", help="État et intégrité SHA-256 de la dernière sauvegarde WMS")
    bkp.add_argument("--backup-dir", type=Path, default=None)
    bkp.add_argument("--max-age-hours", type=float, default=24.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.probe == "diagnostic-local":
            payload = probe_diagnostic_local(args.config)
        elif args.probe == "diagnostic-remote":
            payload = probe_diagnostic_remote(args.target, args.config)
        elif args.probe == "audit-eol":
            payload = probe_audit_eol(args.config, args.inventory, args.catalog)
        else:
            payload = probe_backup_status(args.config, args.backup_dir, args.max_age_hours)
    except Exception as exc:  # pragma: no cover - filet de sécurité Zabbix JSON
        payload = {
            "schema_version": "1.0",
            "generated_at": _utc_now_iso(),
            "status": "error",
            "exit_code": 3,
            "error": str(exc),
        }

    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
