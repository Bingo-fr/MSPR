"""CLI unifiée et menu interactif NTL-SysToolbox (Windows & Linux, stdlib pure)."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any

import audit_obsolescence
from backup import cli as backup_cli
from diagnostic import cli as diagnostic_cli

from . import __version__
from .config import load_config


def sanitized_config(cfg: dict[str, Any]) -> dict[str, Any]:
    """Retourne une copie de la configuration sans jamais exposer aucun mot de passe."""
    clean = json.loads(json.dumps(cfg))
    for section in ("windows", "ubuntu", "mysql"):
        if section in clean and isinstance(clean[section], dict):
            for key in ("password", "diag_password"):
                if key in clean[section]:
                    clean[section][key] = "***" if clean[section][key] else "<non défini>"
    return clean


def _prompt(label: str, default: str = "") -> str:
    suffix = f" [{default}]" if default else ""
    try:
        value = input(f"{label}{suffix} : ").strip()
    except EOFError:
        return default
    return value or default


def run_interactive_menu(config_path: Path | None = None) -> int:
    """Lance le menu interactif NTL-SysToolbox pour les équipes d'exploitation DSI."""
    cfg = load_config(config_path)
    while True:
        print("\n" + "=" * 66)
        print(f"  NTL-SysToolbox v{__version__} — {cfg.get('company', 'NordTransit Logistics')}")
        print("=" * 66)
        print("  [1] Module 1 — Diagnostic local (services + métriques JSON)")
        print("  [2] Module 1 — Diagnostic AD / DNS (DC01 / NordTransit.lan)")
        print("  [3] Module 1 — Diagnostic base MySQL (WMS-DB)")
        print("  [4] Module 1 — Diagnostic complet infrastructure (AD, MySQL, WinRM, SSH)")
        print("  [5] Module 2 — Sauvegarde SQL complète WMS-DB (.sql.gz + SHA-256)")
        print("  [6] Module 2 — Export CSV d'une table WMS-DB (UTF-8 BOM + SHA-256)")
        print("  [7] Module 3 — Lister les versions et dates EOL d'un OS")
        print("  [8] Module 3 — Audit d'obsolescence depuis un inventaire CSV")
        print("  [9] Module 3 — Scan réseau IPv4 (plage CIDR autorisée)")
        print("  [c] Afficher la configuration active (secrets masqués)")
        print("  [0] Quitter")
        print("-" * 66)

        choice = _prompt("Votre choix", "0").casefold()
        cfg_args = ["--config", str(config_path)] if config_path else []

        try:
            if choice == "0":
                print("Au revoir.")
                return 0
            if choice == "c":
                print(json.dumps(sanitized_config(cfg), ensure_ascii=False, indent=2))
            elif choice == "1":
                code = diagnostic_cli.main([*cfg_args, "--target", "local", "--thresholds", "--timestamped"])
                print(f"Code retour supervision : {code}")
            elif choice == "2":
                code = diagnostic_cli.main([*cfg_args, "--target", "ad-dns", "--timestamped"])
                print(f"Code retour supervision : {code}")
            elif choice == "3":
                code = diagnostic_cli.main([*cfg_args, "--target", "mysql", "--timestamped"])
                print(f"Code retour supervision : {code}")
            elif choice == "4":
                code = diagnostic_cli.main([*cfg_args, "--target", "all", "--timestamped"])
                print(f"Code retour supervision : {code}")
            elif choice == "5":
                code = backup_cli.main([*cfg_args, "--timestamped", "dump"])
                print(f"Code retour supervision : {code}")
            elif choice == "6":
                table = _prompt("Nom exact de la table MySQL à exporter", "produits")
                code = backup_cli.main([*cfg_args, "--timestamped", "export-csv", "--table", table])
                print(f"Code retour supervision : {code}")
            elif choice == "7":
                os_name = _prompt("Nom de l'OS (Ubuntu, Windows Server, ESXi, CentOS...)", "Ubuntu")
                offline = _prompt("Mode hors-ligne ? (o/n)", "o").casefold() in {"o", "oui", "y", "yes"}
                args = ["versions", "--os", os_name] + (["--offline"] if offline else [])
                audit_obsolescence.main(args)
            elif choice == "8":
                inv = _prompt("Chemin du CSV d'inventaire", cfg["audit"]["inventory_csv"])
                out_csv = _prompt("Chemin du rapport CSV de sortie", "outputs/audit_obsolescence.csv")
                out_json = _prompt("Chemin du rapport JSON de sortie", "outputs/audit_obsolescence.json")
                offline = _prompt("Mode hors-ligne ? (o/n)", "o").casefold() in {"o", "oui", "y", "yes"}
                args = ["report", "--inventory", inv, "--output", out_csv, "--json-output", out_json, "--supervision-exit"]
                if offline:
                    args.append("--offline")
                code = audit_obsolescence.main(args)
                print(f"Code retour supervision : {code}")
            elif choice == "9":
                cidr = _prompt("Plage CIDR IPv4 autorisée", cfg["audit"]["default_cidr"])
                out_csv = _prompt("Chemin du CSV de découverte", "outputs/inventaire_scan.csv")
                audit_obsolescence.main(["scan", "--cidr", cidr, "--output", out_csv])
            else:
                print("Choix non reconnu. Merci de sélectionner une option du menu.")
        except SystemExit as exc:
            print(f"Action interrompue (code {exc.code}). Retour au menu.")


def _print_help() -> None:
    print(
        f"""NTL-SysToolbox v{__version__} — CLI unifiée NordTransit Logistics

Usage :
  python main.py                        Lance le menu interactif
  python main.py menu [--config PATH]   Lance le menu interactif
  python main.py config-check           Affiche la configuration effective (secrets masqués)
  python main.py diagnostic [OPTIONS]   Module 1 : diagnostic local et distant (AD, MySQL, WinRM, SSH)
  python main.py backup [OPTIONS]       Module 2 : sauvegarde SQL et export CSV MySQL WMS-DB
  python main.py audit [OPTIONS]        Module 3 : scan réseau, versions EOL et rapport obsolescence

Utilisez '--help' après un sous-module (ex. 'python main.py backup --help') pour le détail des options."""
    )


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        return run_interactive_menu()

    cmd = args[0]
    rest = args[1:]

    if cmd in {"-h", "--help", "help"}:
        _print_help()
        return 0
    if cmd == "--version":
        print(f"NTL-SysToolbox {__version__}")
        return 0
    if cmd == "menu":
        cfg_path: Path | None = None
        if len(rest) == 2 and rest[0] == "--config":
            cfg_path = Path(rest[1])
        return run_interactive_menu(cfg_path)
    if cmd == "config-check":
        cfg_path = Path(rest[1]) if len(rest) == 2 and rest[0] == "--config" else None
        print(json.dumps(sanitized_config(load_config(cfg_path)), ensure_ascii=False, indent=2))
        return 0
    if cmd == "diagnostic":
        return diagnostic_cli.main(rest)
    if cmd == "backup":
        return backup_cli.main(rest)
    if cmd == "audit":
        return audit_obsolescence.main(rest)

    print(f"Commande inconnue : {cmd!r}. Utilisez --help pour afficher l'aide.", file=sys.stderr)
    return 2
