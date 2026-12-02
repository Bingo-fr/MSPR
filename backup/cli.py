"""Interface en ligne de commande du module de sauvegarde MySQL WMS-DB."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from ntl_toolbox.config import load_config, timestamped_path

from .wms_backup import backup_mysql_sql, export_table_csv, list_tables


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m backup",
        description="Sauvegarde logique MySQL (dump SQL) et export CSV par table pour WMS-DB.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Fichier de configuration JSON externe (surchargé par les variables .env).",
    )
    parser.add_argument(
        "--json-output",
        type=Path,
        default=None,
        help="Enregistre aussi le rapport JSON dans ce fichier.",
    )
    parser.add_argument(
        "--timestamped",
        action="store_true",
        help="Enregistre automatiquement le rapport JSON horodaté dans outputs/.",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    dump_cmd = sub.add_parser("dump", help="Réaliser un dump SQL complet horodaté de WMS-DB")
    dump_cmd.add_argument("--output-dir", type=Path, default=None, help="Répertoire de destination des sauvegardes")
    dump_cmd.add_argument("--no-compress", action="store_true", help="Désactiver la compression .sql.gz")

    csv_cmd = sub.add_parser("export-csv", help="Exporter une table MySQL au format CSV (UTF-8 BOM)")
    csv_cmd.add_argument("--table", required=True, help="Nom exact de la table à exporter")
    csv_cmd.add_argument("--output-dir", type=Path, default=None, help="Répertoire de destination du CSV")
    csv_cmd.add_argument("--delimiter", default=None, help="Délimiteur CSV (défaut : ';')")

    sub.add_parser("tables", help="Lister les tables de la base MySQL WMS-DB")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    cfg = load_config(args.config)
    db = cfg["mysql"]
    bkp = cfg["backup"]

    if args.command == "dump":
        out_dir = args.output_dir or Path(bkp["output_dir"])
        compress = False if args.no_compress else bool(bkp.get("compress", True))
        report = backup_mysql_sql(
            host=db["host"],
            port=int(db["port"]),
            database=db["database"],
            user=db.get("user", ""),
            password=db.get("password", ""),
            output_dir=out_dir,
            compress=compress,
        )
    elif args.command == "export-csv":
        out_dir = args.output_dir or Path(bkp["output_dir"])
        delimiter = args.delimiter or str(bkp.get("csv_delimiter", ";"))
        report = export_table_csv(
            host=db["host"],
            port=int(db["port"]),
            database=db["database"],
            user=db.get("user", ""),
            password=db.get("password", ""),
            table=args.table,
            output_dir=out_dir,
            delimiter=delimiter,
        )
    else:
        report = list_tables(
            host=db["host"],
            port=int(db["port"]),
            database=db["database"],
            user=db.get("user", ""),
            password=db.get("password", ""),
        )

    rendered = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    sys.stdout.write(rendered)

    json_dest = args.json_output
    if json_dest is None and args.timestamped:
        json_dest = timestamped_path(cfg.get("output_dir", "outputs"), f"backup_{args.command}", ".json")
    if json_dest is not None:
        json_dest.parent.mkdir(parents=True, exist_ok=True)
        json_dest.write_text(rendered, encoding="utf-8")

    return int(report.get("exit_code", 3))
