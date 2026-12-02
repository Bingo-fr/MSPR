"""Interactive entry point for NTL-SysToolbox."""

from __future__ import annotations

import sys
from dataclasses import replace
from getpass import getpass
from pathlib import Path

import audit_obsolescence
from diagnostic.cli import main as diagnostic_main
from wms_backup import create_sql_dump, export_table_csv, load_config


def _ask_path(prompt: str) -> Path | None:
    answer = input(prompt).strip()
    return Path(answer).expanduser() if answer else None


def _print_menu() -> None:
    print(
        "\nNTL-SysToolbox\n"
        "1. Diagnostic local\n"
        "2. Sauvegarder la base WMS (SQL)\n"
        "3. Exporter une table MySQL (CSV)\n"
        "4. Rapport d'obsolescence depuis un inventaire CSV\n"
        "0. Quitter"
    )


def main() -> int:
    exit_code = 0
    while True:
        _print_menu()
        try:
            choice = input("Votre choix : ").strip()
        except EOFError:
            return exit_code

        if choice == "0":
            return exit_code
        if choice == "1":
            try:
                output = _ask_path("Fichier JSON de sortie (vide = écran) : ")
                arguments = ["--output", str(output)] if output else []
                exit_code = max(exit_code, diagnostic_main(arguments))
            except EOFError:
                return exit_code
            continue
        if choice not in {"2", "3", "4"}:
            print("Choix invalide.")
            continue

        try:
            if choice in {"2", "3"}:
                config = load_config()
                if not config.password:
                    config = replace(
                        config,
                        password=getpass("Mot de passe MySQL (vide si aucun) : "),
                    )

                if choice == "2":
                    output = _ask_path("Fichier SQL de sortie (vide = dossier configuré) : ")
                    result = create_sql_dump(config, output)
                    print(f"Sauvegarde SQL créée : {result}")
                else:
                    table = input("Nom de la table MySQL : ").strip()
                    output = _ask_path("Fichier CSV de sortie (vide = dossier configuré) : ")
                    result = export_table_csv(config, table, output)
                    print(f"Export CSV créé : {result}")
            else:
                inventory = _ask_path("Chemin de l'inventaire CSV : ")
                if inventory is None:
                    raise ValueError("Le chemin de l'inventaire CSV est obligatoire.")
                output = _ask_path("Fichier de rapport (vide = rapport_obsolescence.csv) : ")
                output = output or Path("rapport_obsolescence.csv")
                result = audit_obsolescence.main(
                    ["report", "--inventory", str(inventory), "--output", str(output)]
                )
                exit_code = max(exit_code, result)
        except EOFError:
            return exit_code
        except (OSError, RuntimeError, ValueError) as exc:
            print(f"Erreur : {exc}", file=sys.stderr)
            exit_code = max(exit_code, 2)


if __name__ == "__main__":
    raise SystemExit(main())
