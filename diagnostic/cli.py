"""Interface en ligne de commande du diagnostic système local et distant."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from ntl_toolbox.config import load_config, timestamped_path

from .core import collect_report
from .metrics import METRIC_NAMES
from .output import render_json, write_json
from .remote import run_remote_diagnostic

TARGET_CHOICES = ("local", "ad-dns", "mysql", "windows", "ubuntu", "all")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m diagnostic",
        description="Collecte des services et métriques système (local et infrastructure NTL) en JSON.",
    )
    parser.add_argument(
        "--target",
        choices=TARGET_CHOICES,
        default="local",
        help="Cible de diagnostic : local (défaut), ad-dns, mysql, windows, ubuntu ou all.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Fichier de configuration JSON externe (surchargé par les variables d'environnement).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Fichier JSON de destination (par défaut, le rapport est écrit sur stdout).",
    )
    parser.add_argument(
        "--timestamped",
        action="store_true",
        help="Enregistre automatiquement un rapport JSON horodaté dans le dossier outputs/.",
    )
    parser.add_argument(
        "--metrics",
        default=",".join(METRIC_NAMES),
        help=f"Métriques locales séparées par des virgules (choix : {', '.join(METRIC_NAMES)}).",
    )
    parser.add_argument(
        "--no-services",
        action="store_true",
        help="Ne pas inventorier les services locaux.",
    )
    parser.add_argument(
        "--thresholds",
        action="store_true",
        help="Évalue les seuils CPU/RAM/Disque (codes retour supervision 0=OK, 1=WARN, 2=CRIT).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="Délai maximal en secondes pour les vérifications (défaut : 10).",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=0.1,
        help="Intervalle d'échantillonnage CPU en secondes (0 < intervalle <= 10).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout doit être supérieur à zéro.")
    if args.interval <= 0 or args.interval > 10:
        parser.error("--interval doit être supérieur à zéro et inférieur ou égal à 10.")

    if args.target == "local":
        raw_metrics = args.metrics.split(",")
        if any(not name.strip() for name in raw_metrics):
            parser.error("--metrics ne doit pas contenir de nom vide.")
        metrics = [name.strip() for name in raw_metrics]
        unknown = sorted(set(metrics) - set(METRIC_NAMES))
        if unknown:
            parser.error(f"Métrique(s) inconnue(s) : {', '.join(unknown)}")

        thresholds = load_config(args.config).get("thresholds") if args.thresholds else None
        if args.thresholds:
            report = collect_report(
                metrics=metrics,
                include_services=not args.no_services,
                timeout=args.timeout,
                interval=args.interval,
                thresholds=thresholds,
            )
        else:
            report = collect_report(
                metrics=metrics,
                include_services=not args.no_services,
                timeout=args.timeout,
                interval=args.interval,
            )
        default_exit = 0 if report["status"] == "ok" else (report.get("exit_code", 1) if args.thresholds else 1)
    else:
        cfg = load_config(args.config)
        targets = ["ad-dns", "mysql", "windows", "ubuntu"] if args.target == "all" else [args.target]
        report = run_remote_diagnostic(cfg, targets=targets, timeout=min(args.timeout, 10.0))
        default_exit = int(report.get("exit_code", 3))

    destination = args.output
    if destination is None and args.timestamped:
        cfg_out = load_config(args.config).get("output_dir", "outputs")
        destination = timestamped_path(cfg_out, f"diagnostic_{args.target}", ".json")

    try:
        if destination is None:
            sys.stdout.write(render_json(report))
        else:
            write_json(destination, report)
            print(f"Rapport de diagnostic écrit dans {destination} ({report['status']}).", file=sys.stderr)
    except OSError as exc:
        print(f"Erreur : impossible d'écrire le rapport : {exc}", file=sys.stderr)
        return 2

    return default_exit
