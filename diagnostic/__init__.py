"""Diagnostic local des services et des métriques système."""

from .core import collect_report
from .output import render_json, write_json

__all__ = ["collect_report", "render_json", "write_json"]
