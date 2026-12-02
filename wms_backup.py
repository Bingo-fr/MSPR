"""Exports MySQL du WMS sans exposer les identifiants dans la ligne de commande."""

from __future__ import annotations

import configparser
import csv
import os
import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import IO, Iterator, Mapping


_TABLE_IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_$]*\Z")


@dataclass(frozen=True)
class MySQLConfig:
    host: str
    port: int
    user: str
    password: str = field(repr=False)
    database: str
    backup_dir: Path
    export_dir: Path


def load_config(
    path: Path = Path("config.ini"),
    environ: Mapping[str, str] | None = None,
) -> MySQLConfig:
    """Load local INI settings, then apply NTL_* environment overrides."""
    variables = os.environ if environ is None else environ
    parser = configparser.ConfigParser(interpolation=None)
    config_path = Path(path)
    if config_path.exists():
        try:
            with config_path.open("r", encoding="utf-8") as source:
                parser.read_file(source)
        except (configparser.Error, UnicodeError) as exc:
            raise ValueError(f"Configuration invalide dans {config_path} : {exc}") from exc

    mysql = parser["mysql"] if parser.has_section("mysql") else {}
    paths = parser["paths"] if parser.has_section("paths") else {}
    host = variables.get("NTL_DB_HOST", mysql.get("host", "localhost")).strip()
    user = variables.get("NTL_DB_USER", mysql.get("user", "")).strip()
    password = variables.get("NTL_DB_PASSWORD", mysql.get("password", ""))
    database = variables.get("NTL_DB_NAME", mysql.get("database", "")).strip()
    raw_port = variables.get("NTL_DB_PORT", mysql.get("port", "3306")).strip()

    try:
        port = int(raw_port)
    except ValueError as exc:
        raise ValueError("NTL_DB_PORT doit être un entier entre 1 et 65535.") from exc
    if not 1 <= port <= 65535:
        raise ValueError("NTL_DB_PORT doit être un entier entre 1 et 65535.")

    missing = [
        name
        for name, value in (("NTL_DB_USER", user), ("NTL_DB_NAME", database))
        if not value
    ]
    if missing:
        raise ValueError(
            "Configuration MySQL incomplète : renseignez "
            + " et ".join(missing)
            + " dans config.ini ou dans l'environnement."
        )

    for name, value in (
        ("hôte", host),
        ("utilisateur", user),
        ("mot de passe", password),
        ("base", database),
    ):
        if "\n" in value or "\r" in value:
            raise ValueError(f"La valeur MySQL « {name} » ne peut pas contenir de saut de ligne.")

    backup_dir = Path(
        variables.get("NTL_BACKUP_DIR", paths.get("backup_dir", "backups"))
    ).expanduser()
    export_dir = Path(
        variables.get("NTL_EXPORT_DIR", paths.get("export_dir", "exports"))
    ).expanduser()
    return MySQLConfig(
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
        backup_dir=backup_dir,
        export_dir=export_dir,
    )


def _client_executable(name: str) -> str:
    executable = shutil.which(name)
    if executable is None:
        raise FileNotFoundError(
            f"Commande {name!r} introuvable. Installez les outils client MySQL "
            "et vérifiez le PATH."
        )
    return executable


def _option_value(value: str) -> str:
    if "\n" in value or "\r" in value:
        raise ValueError("Les paramètres MySQL ne peuvent pas contenir de saut de ligne.")
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


@contextmanager
def _client_defaults(config: MySQLConfig) -> Iterator[Path]:
    path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            prefix="ntl-mysql-",
            suffix=".cnf",
            delete=False,
        ) as defaults:
            path = Path(defaults.name)
            if os.name != "nt":
                os.chmod(path, 0o600)
            defaults.write(
                "[client]\n"
                f"host={_option_value(config.host)}\n"
                f"port={config.port}\n"
                f"user={_option_value(config.user)}\n"
                f"password={_option_value(config.password)}\n"
                "default-character-set=utf8mb4\n"
            )
        yield path
    finally:
        if path is not None and path.exists():
            path.unlink()


@contextmanager
def _atomic_text_output(destination: Path) -> Iterator[IO[str]]:
    target = Path(destination).expanduser()
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        raise FileExistsError(f"Le fichier de destination existe déjà : {target}")

    temporary_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="",
            prefix=f".{target.name}.",
            suffix=".tmp",
            dir=target.parent,
            delete=False,
        ) as temporary:
            temporary_path = Path(temporary.name)
            yield temporary
        if target.exists():
            raise FileExistsError(f"Le fichier de destination existe déjà : {target}")
        os.replace(temporary_path, target)
    finally:
        if temporary_path is not None and temporary_path.exists():
            temporary_path.unlink()


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def create_sql_dump(config: MySQLConfig, output: Path | None = None) -> Path:
    """Crée un dump SQL horodaté sans laisser de fichier partiel."""
    destination = Path(
        output or config.backup_dir / f"wms_{_timestamp()}.sql"
    ).expanduser()
    if destination.exists():
        raise FileExistsError(f"Le fichier de destination existe déjà : {destination}")
    executable = _client_executable("mysqldump")
    with _client_defaults(config) as defaults:
        command = [
            executable,
            f"--defaults-extra-file={defaults}",
            "--single-transaction",
            "--quick",
            "--routines",
            "--events",
            "--triggers",
            "--hex-blob",
            "--default-character-set=utf8mb4",
            "--databases",
            config.database,
        ]
        with _atomic_text_output(destination) as dump:
            result = subprocess.run(
                command,
                stdout=dump,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if result.returncode != 0:
                detail = (result.stderr or "").strip()
                suffix = f" : {detail}" if detail else ""
                raise RuntimeError(
                    f"mysqldump a échoué avec le code {result.returncode}{suffix}"
                )
            dump.flush()
            if Path(dump.name).stat().st_size == 0:
                raise RuntimeError("mysqldump n'a produit aucun contenu.")
    return destination


def _decode_mysql_field(value: str) -> str:
    if value == r"\N":
        return ""
    escaped = {
        "0": "\0",
        "b": "\b",
        "t": "\t",
        "n": "\n",
        "r": "\r",
        "Z": "\x1a",
        "\\": "\\",
    }
    decoded: list[str] = []
    index = 0
    while index < len(value):
        if value[index] == "\\" and index + 1 < len(value):
            next_character = value[index + 1]
            if next_character in escaped:
                decoded.append(escaped[next_character])
            else:
                decoded.extend(("\\", next_character))
            index += 2
        else:
            decoded.append(value[index])
            index += 1
    return "".join(decoded)


def export_table_csv(
    config: MySQLConfig,
    table: str,
    output: Path | None = None,
) -> Path:
    """Exporte une table MySQL sans charger toutes ses lignes en mémoire."""
    if not _TABLE_IDENTIFIER.fullmatch(table):
        raise ValueError(
            "Nom de table invalide : seuls les caractères alphanumériques, « _ » "
            "et « $ » sont autorisés, avec une lettre ou « _ » en premier."
        )

    destination = Path(
        output or config.export_dir / f"{table}_{_timestamp()}.csv"
    ).expanduser()
    if destination.exists():
        raise FileExistsError(f"Le fichier de destination existe déjà : {destination}")
    executable = _client_executable("mysql")
    query = f"SELECT * FROM `{table}`"
    with _client_defaults(config) as defaults:
        command = [
            executable,
            f"--defaults-extra-file={defaults}",
            "--batch",
            "--execute",
            query,
            "--database",
            config.database,
        ]
        with tempfile.TemporaryFile(mode="w+t", encoding="utf-8", newline="") as raw_export:
            result = subprocess.run(
                command,
                stdout=raw_export,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if result.returncode != 0:
                detail = (result.stderr or "").strip()
                suffix = f" : {detail}" if detail else ""
                raise RuntimeError(
                    f"mysql a échoué avec le code {result.returncode}{suffix}"
                )

            raw_export.seek(0)
            with _atomic_text_output(destination) as csv_file:
                writer = csv.writer(csv_file)
                field_count: int | None = None
                for line_number, raw_line in enumerate(raw_export, start=1):
                    fields = [
                        _decode_mysql_field(field)
                        for field in raw_line.rstrip("\r\n").split("\t")
                    ]
                    if field_count is None:
                        if not fields or not fields[0]:
                            raise RuntimeError("mysql n'a retourné aucun nom de colonne.")
                        field_count = len(fields)
                    elif len(fields) != field_count:
                        raise RuntimeError(
                            f"Réponse mysql invalide à la ligne {line_number} : "
                            "le nombre de colonnes ne correspond pas à l'en-tête."
                        )
                    writer.writerow(fields)
                if field_count is None:
                    raise RuntimeError("mysql n'a retourné aucun en-tête de colonnes.")
    return destination
