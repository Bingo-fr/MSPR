"""NTL-SysToolbox — Boîte à outils d'exploitation et d'audit pour NordTransit Logistics."""

from .config import (
    EXIT_CRITICAL,
    EXIT_OK,
    EXIT_UNKNOWN,
    EXIT_WARNING,
    load_config,
    load_dotenv_file,
    timestamped_path,
)

__version__ = "1.0.0"

__all__ = [
    "EXIT_CRITICAL",
    "EXIT_OK",
    "EXIT_UNKNOWN",
    "EXIT_WARNING",
    "__version__",
    "load_config",
    "load_dotenv_file",
    "timestamped_path",
]
