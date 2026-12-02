"""Sérialisation stable des résultats de diagnostic."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def render_json(report: dict[str, Any]) -> str:
    """Encode un rapport JSON UTF-8 lisible sans valeurs non standard."""
    return json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def write_json(path: Path, report: dict[str, Any]) -> None:
    """Écrit le rapport JSON dans un fichier UTF-8 (crée les dossiers parents si besoin)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as destination:
        destination.write(render_json(report))
