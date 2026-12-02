"""Sauvegarde MySQL multiplateforme (Windows/Linux) pour la base WMS-DB de NTL.

Fonctionnalités :
- Sauvegarde logique complète SQL (`mysqldump` avec `MYSQL_PWD` ou fallback Python `pymysql`)
- Compression `.sql.gz` optionnelle
- Export CSV UTF-8 (avec BOM pour Excel FR) par table validée (anti-injection SQL)
- Vérification d'intégrité (fichier non vide + empreinte SHA-256)
- Rapport JSON horodaté et codes retour supervision (0=OK, 2=CRITICAL, 3=UNKNOWN)
"""

from __future__ import annotations

import csv
from datetime import date, datetime, timezone
from decimal import Decimal
import gzip
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any

from ntl_toolbox.config import EXIT_CRITICAL, EXIT_OK, EXIT_UNKNOWN

IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9_]+$")


def validate_identifier(name: str, kind: str = "table") -> str:
    """Valide strictement un identifiant SQL (lettres, chiffres, underscore) contre l'injection."""
    cleaned = name.strip()
    if not cleaned or not IDENTIFIER_RE.match(cleaned):
        raise ValueError(
            f"Nom de {kind} invalide : {name!r}. Seuls les caractères [A-Za-z0-9_] sont autorisés."
        )
    return cleaned


def sha256_file(path: Path) -> str:
    """Calcule l'empreinte SHA-256 d'un fichier et écrit le fichier .sha256 associé."""
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(65536), b""):
            digest.update(chunk)
    hex_digest = digest.hexdigest()
    checksum_path = path.with_name(path.name + ".sha256")
    checksum_path.write_text(f"{hex_digest}  {path.name}\n", encoding="utf-8")
    return hex_digest


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _utc_stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def _sql_literal(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float, Decimal)):
        return str(value)
    if isinstance(value, (datetime, date)):
        return "'" + value.isoformat(sep=" ") + "'" if isinstance(value, datetime) else f"'{value.isoformat()}'"
    if isinstance(value, (bytes, bytearray)):
        return "0x" + value.hex()
    escaped = str(value).replace("\\", "\\\\").replace("'", "''").replace("\n", "\\n").replace("\r", "\\r")
    return f"'{escaped}'"


def _connect_mysql(
    host: str,
    port: int,
    database: str,
    user: str,
    password: str,
    timeout: int = 10,
) -> Any:
    try:
        import pymysql  # type: ignore
    except ImportError as exc:
        raise RuntimeError("Le paquet 'pymysql' est requis (pip install pymysql).") from exc
    return pymysql.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database=database,
        charset="utf8mb4",
        connect_timeout=timeout,
        read_timeout=max(timeout, 30),
        write_timeout=max(timeout, 30),
    )


def _dump_with_mysqldump(
    mysqldump_bin: str,
    host: str,
    port: int,
    database: str,
    user: str,
    password: str,
    sql_path: Path,
    timeout: int = 300,
) -> None:
    """Exécute mysqldump sans jamais exposer le mot de passe en argument de ligne de commande."""
    env = os.environ.copy()
    env["MYSQL_PWD"] = password
    command = [
        mysqldump_bin,
        f"--host={host}",
        f"--port={port}",
        f"--user={user}",
        "--single-transaction",
        "--routines",
        "--triggers",
        "--quick",
        "--hex-blob",
        "--default-character-set=utf8mb4",
        database,
    ]
    with sql_path.open("wb") as target:
        completed = subprocess.run(
            command,
            stdout=target,
            stderr=subprocess.PIPE,
            env=env,
            timeout=timeout,
            check=False,
        )
    if completed.returncode != 0:
        err = completed.stderr.decode("utf-8", errors="replace").strip()
        if sql_path.exists():
            sql_path.unlink()
        raise RuntimeError(err or f"mysqldump a échoué avec le code {completed.returncode}.")


def _dump_with_pymysql(
    host: str,
    port: int,
    database: str,
    user: str,
    password: str,
    sql_path: Path,
    timeout: int = 10,
) -> int:
    """Fallback pur Python (via pymysql) si le binaire mysqldump n'est pas installé."""
    conn = _connect_mysql(host, port, database, user, password, timeout=timeout)
    table_count = 0
    try:
        with conn.cursor() as cursor, sql_path.open("w", encoding="utf-8", newline="\n") as out:
            out.write(f"-- NTL-SysToolbox MySQL logical backup\n")
            out.write(f"-- Database: `{database}` | Generated UTC: {_utc_now_iso()}\n")
            out.write("SET FOREIGN_KEY_CHECKS=0;\n\n")

            cursor.execute("SHOW FULL TABLES WHERE Table_type = 'BASE TABLE'")
            tables = [row[0] for row in cursor.fetchall()]
            table_count = len(tables)

            for raw_table in tables:
                table = validate_identifier(str(raw_table), kind="table")
                cursor.execute(f"SHOW CREATE TABLE `{table}`")
                create_row = cursor.fetchone()
                out.write(f"DROP TABLE IF EXISTS `{table}`;\n")
                out.write(f"{create_row[1]};\n\n")

                cursor.execute(f"SELECT * FROM `{table}`")
                rows = cursor.fetchall()
                if rows:
                    cols = ", ".join(f"`{desc[0]}`" for desc in cursor.description)
                    for row in rows:
                        vals = ", ".join(_sql_literal(v) for v in row)
                        out.write(f"INSERT INTO `{table}` ({cols}) VALUES ({vals});\n")
                    out.write("\n")

            out.write("SET FOREIGN_KEY_CHECKS=1;\n")
    finally:
        conn.close()
    return table_count


def backup_mysql_sql(
    host: str,
    port: int,
    database: str,
    user: str,
    password: str,
    output_dir: str | Path = "backups",
    compress: bool = True,
    timeout: int = 300,
) -> dict[str, Any]:
    """Réalise une sauvegarde SQL complète horodatée de la base WMS-DB avec SHA-256."""
    started_at = _utc_now_iso()
    try:
        db_name = validate_identifier(database, kind="base de données")
    except ValueError as exc:
        return {
            "schema_version": "1.0",
            "generated_at": started_at,
            "module": "backup_sql",
            "status": "unknown",
            "exit_code": EXIT_UNKNOWN,
            "error": str(exc),
            "result": None,
        }

    if not user or not password:
        return {
            "schema_version": "1.0",
            "generated_at": started_at,
            "module": "backup_sql",
            "status": "unknown",
            "exit_code": EXIT_UNKNOWN,
            "error": "Identifiants MySQL manquants (NTL_MYSQL_USER / NTL_MYSQL_PASSWORD).",
            "result": None,
        }

    dest_dir = Path(output_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    raw_sql = dest_dir / f"{db_name}_dump_{_utc_stamp()}.sql"
    method = "mysqldump"

    try:
        mysqldump_bin = shutil.which("mysqldump")
        if mysqldump_bin:
            _dump_with_mysqldump(
                mysqldump_bin, host, port, db_name, user, password, raw_sql, timeout=timeout
            )
        else:
            method = "pymysql"
            _dump_with_pymysql(host, port, db_name, user, password, raw_sql, timeout=min(timeout, 30))

        if not raw_sql.is_file() or raw_sql.stat().st_size == 0:
            if raw_sql.exists():
                raw_sql.unlink()
            raise RuntimeError("Le fichier dump SQL généré est vide.")

        final_path = raw_sql
        if compress:
            gz_path = raw_sql.with_name(raw_sql.name + ".gz")
            with raw_sql.open("rb") as src, gzip.open(gz_path, "wb") as dst:
                shutil.copyfileobj(src, dst)
            raw_sql.unlink()
            final_path = gz_path

        size_bytes = final_path.stat().st_size
        if size_bytes == 0:
            raise RuntimeError("L'archive SQL compressée est vide.")
        checksum = sha256_file(final_path)
    except Exception as exc:
        return {
            "schema_version": "1.0",
            "generated_at": _utc_now_iso(),
            "module": "backup_sql",
            "status": "critical",
            "exit_code": EXIT_CRITICAL,
            "error": f"Échec de sauvegarde SQL ({method}) : {exc}",
            "result": None,
        }

    return {
        "schema_version": "1.0",
        "generated_at": _utc_now_iso(),
        "module": "backup_sql",
        "status": "ok",
        "exit_code": EXIT_OK,
        "error": None,
        "result": {
            "host": host,
            "port": port,
            "database": db_name,
            "method": method,
            "file": str(final_path),
            "checksum_file": str(final_path.with_name(final_path.name + ".sha256")),
            "sha256": checksum,
            "size_bytes": size_bytes,
            "compressed": compress,
        },
    }


def list_tables(
    host: str,
    port: int,
    database: str,
    user: str,
    password: str,
    timeout: int = 10,
) -> dict[str, Any]:
    """Retourne la liste des tables disponibles dans la base MySQL WMS-DB."""
    if not user or not password:
        return {
            "schema_version": "1.0",
            "generated_at": _utc_now_iso(),
            "module": "backup_tables",
            "status": "unknown",
            "exit_code": EXIT_UNKNOWN,
            "error": "Identifiants MySQL manquants (NTL_MYSQL_USER / NTL_MYSQL_PASSWORD).",
            "result": None,
        }
    try:
        db_name = validate_identifier(database, kind="base de données")
        conn = _connect_mysql(host, port, db_name, user, password, timeout=timeout)
        try:
            with conn.cursor() as cursor:
                cursor.execute("SHOW TABLES")
                tables = sorted(str(row[0]) for row in cursor.fetchall())
        finally:
            conn.close()
    except Exception as exc:
        return {
            "schema_version": "1.0",
            "generated_at": _utc_now_iso(),
            "module": "backup_tables",
            "status": "critical",
            "exit_code": EXIT_CRITICAL,
            "error": f"Impossible de lister les tables : {exc}",
            "result": None,
        }

    return {
        "schema_version": "1.0",
        "generated_at": _utc_now_iso(),
        "module": "backup_tables",
        "status": "ok",
        "exit_code": EXIT_OK,
        "error": None,
        "result": {"database": db_name, "count": len(tables), "tables": tables},
    }


def export_table_csv(
    host: str,
    port: int,
    database: str,
    user: str,
    password: str,
    table: str,
    output_dir: str | Path = "backups",
    delimiter: str = ";",
    timeout: int = 30,
) -> dict[str, Any]:
    """Exporte une table MySQL en CSV UTF-8 BOM avec contrôle d'existence et empreinte SHA-256."""
    try:
        db_name = validate_identifier(database, kind="base de données")
        table_name = validate_identifier(table, kind="table")
    except ValueError as exc:
        return {
            "schema_version": "1.0",
            "generated_at": _utc_now_iso(),
            "module": "backup_csv",
            "status": "unknown",
            "exit_code": EXIT_UNKNOWN,
            "error": str(exc),
            "result": None,
        }

    if not user or not password:
        return {
            "schema_version": "1.0",
            "generated_at": _utc_now_iso(),
            "module": "backup_csv",
            "status": "unknown",
            "exit_code": EXIT_UNKNOWN,
            "error": "Identifiants MySQL manquants (NTL_MYSQL_USER / NTL_MYSQL_PASSWORD).",
            "result": None,
        }

    dest_dir = Path(output_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    csv_path = dest_dir / f"{db_name}_{table_name}_{_utc_stamp()}.csv"

    try:
        conn = _connect_mysql(host, port, db_name, user, password, timeout=timeout)
        try:
            with conn.cursor() as cursor:
                cursor.execute("SHOW TABLES")
                existing = {str(row[0]) for row in cursor.fetchall()}
                if table_name not in existing:
                    raise ValueError(
                        f"Table « {table_name} » introuvable dans « {db_name} ». "
                        f"Tables disponibles : {', '.join(sorted(existing)) or 'aucune'}."
                    )
                cursor.execute(f"SELECT * FROM `{table_name}`")
                headers = [desc[0] for desc in cursor.description]
                rows = cursor.fetchall()
        finally:
            conn.close()

        with csv_path.open("w", encoding="utf-8-sig", newline="") as target:
            writer = csv.writer(target, delimiter=delimiter)
            writer.writerow(headers)
            for row in rows:
                writer.writerow(["" if value is None else str(value) for value in row])

        size_bytes = csv_path.stat().st_size
        if size_bytes == 0:
            raise RuntimeError("Le fichier CSV généré est vide.")
        checksum = sha256_file(csv_path)
    except Exception as exc:
        if csv_path.exists():
            csv_path.unlink()
        return {
            "schema_version": "1.0",
            "generated_at": _utc_now_iso(),
            "module": "backup_csv",
            "status": "critical",
            "exit_code": EXIT_CRITICAL,
            "error": f"Échec de l'export CSV de « {table_name} » : {exc}",
            "result": None,
        }

    return {
        "schema_version": "1.0",
        "generated_at": _utc_now_iso(),
        "module": "backup_csv",
        "status": "ok",
        "exit_code": EXIT_OK,
        "error": None,
        "result": {
            "host": host,
            "port": port,
            "database": db_name,
            "table": table_name,
            "row_count": len(rows),
            "columns": headers,
            "file": str(csv_path),
            "checksum_file": str(csv_path.with_name(csv_path.name + ".sha256")),
            "sha256": checksum,
            "size_bytes": size_bytes,
            "delimiter": delimiter,
        },
    }
