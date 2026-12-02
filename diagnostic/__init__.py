"""Diagnostic local et distant des services et métriques système NTL."""

from .core import collect_report, compute_exit_code, detect_os_version, evaluate_threshold
from .output import render_json, write_json
from .remote import (
    check_ad_dns,
    check_mysql,
    check_ubuntu_ssh,
    check_windows_winrm,
    run_remote_diagnostic,
)

__all__ = [
    "check_ad_dns",
    "check_mysql",
    "check_ubuntu_ssh",
    "check_windows_winrm",
    "collect_report",
    "compute_exit_code",
    "detect_os_version",
    "evaluate_threshold",
    "render_json",
    "run_remote_diagnostic",
    "write_json",
]
