"""Interface en ligne de commande du diagnostic système local."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

from .core import collect_report
from .metrics import METRIC_NAMES
from .output import render_json, write_json


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m diagnostic",
        description="Collecte des services et métriques du système local en JSON.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Fichier JSON de destination (par défaut, le rapport est écrit sur stdout).",
    )
    parser.add_argument(
        "--metrics",
        default=",".join(METRIC_NAMES),
        help=f"Métriques séparées par des virgules (choix : {', '.join(METRIC_NAMES)}).",
    )
    parser.add_argument(
        "--no-services",
        action="store_true",
        help="Ne pas inventorier les services locaux.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=10.0,
        help="Délai maximal en secondes pour l'inventaire des services (défaut : 10).",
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

    raw_metrics = args.metrics.split(",")
    if any(not name.strip() for name in raw_metrics):
        parser.error("--metrics ne doit pas contenir de nom vide.")
    metrics = [name.strip() for name in raw_metrics]
    unknown = sorted(set(metrics) - set(METRIC_NAMES))
    if unknown:
        parser.error(f"Métrique(s) inconnue(s) : {', '.join(unknown)}")
    if args.no_services and not metrics:
        parser.error("Au moins un contrôle doit être demandé.")

    report = collect_report(
        metrics=metrics,
        include_services=not args.no_services,
        timeout=args.timeout,
        interval=args.interval,
    )
    try:
        if args.output is None:
            sys.stdout.write(render_json(report))
        else:
            write_json(args.output, report)
            print(f"Rapport de diagnostic écrit dans {args.output} ({report['status']}).", file=sys.stderr)
    except OSError as exc:
        print(f"Erreur : impossible d'écrire le rapport : {exc}", file=sys.stderr)
        return 2

    return 0 if report["status"] == "ok" else 1
