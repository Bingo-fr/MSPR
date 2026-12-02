import csv
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

import wms_backup


def make_config(directory: Path, **overrides: object) -> wms_backup.MySQLConfig:
    values = {
        "host": "db.example",
        "port": 3306,
        "user": "backup",
        "password": "top-secret",
        "database": "wms",
        "backup_dir": directory / "backups",
        "export_dir": directory / "exports",
    }
    values.update(overrides)
    return wms_backup.MySQLConfig(**values)


class ConfigurationTests(unittest.TestCase):
    def test_environment_overrides_ini_without_exposing_password_in_repr(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "config.ini"
            config_path.write_text(
                "[mysql]\nhost = ini-db\nport = 3307\nuser = ini-user\n"
                "password = ini-password\ndatabase = ini-wms\n"
                "[paths]\nbackup_dir = ini-backups\n",
                encoding="utf-8",
            )
            config = wms_backup.load_config(
                config_path,
                {
                    "NTL_DB_HOST": "env-db",
                    "NTL_DB_PASSWORD": "env-secret",
                    "NTL_EXPORT_DIR": str(Path(directory) / "exports"),
                },
            )

        self.assertEqual(config.host, "env-db")
        self.assertEqual(config.port, 3307)
        self.assertEqual(config.password, "env-secret")
        self.assertEqual(config.database, "ini-wms")
        self.assertNotIn("env-secret", repr(config))

    def test_rejects_missing_database_credentials(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "NTL_DB_USER"):
                wms_backup.load_config(Path(directory) / "missing.ini", {})

    def test_reports_invalid_ini(self):
        with tempfile.TemporaryDirectory() as directory:
            config_path = Path(directory) / "config.ini"
            config_path.write_text("[mysql\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Configuration invalide"):
                wms_backup.load_config(config_path, {})


class BackupTests(unittest.TestCase):
    def test_dump_keeps_password_out_of_command_and_removes_temporary_defaults(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "backup.sql"
            config = make_config(Path(directory))
            captured: dict[str, object] = {}

            def run(command, **kwargs):
                captured["command"] = command
                defaults = Path(command[1].split("=", 1)[1])
                captured["defaults"] = defaults
                captured["contents"] = defaults.read_text(encoding="utf-8")
                kwargs["stdout"].write("-- WMS dump\n")
                return CompletedProcess(command, 0, stderr="")

            with patch.object(wms_backup.shutil, "which", return_value="mysqldump"), patch.object(
                wms_backup.subprocess, "run", side_effect=run
            ):
                result = wms_backup.create_sql_dump(config, destination)

            command = captured["command"]
            self.assertNotIn(config.password, command)
            self.assertIn('password="top-secret"', captured["contents"])
            self.assertFalse(Path(captured["defaults"]).exists())
            self.assertEqual(result.read_text(encoding="utf-8"), "-- WMS dump\n")

    def test_failed_dump_does_not_leave_partial_output_or_credentials_file(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "backup.sql"
            config = make_config(Path(directory))
            defaults_path: list[Path] = []

            def run(command, **_kwargs):
                defaults_path.append(Path(command[1].split("=", 1)[1]))
                return CompletedProcess(command, 1, stderr="access denied")

            with patch.object(wms_backup.shutil, "which", return_value="mysqldump"), patch.object(
                wms_backup.subprocess, "run", side_effect=run
            ):
                with self.assertRaisesRegex(RuntimeError, "access denied"):
                    wms_backup.create_sql_dump(config, destination)

            self.assertFalse(destination.exists())
            self.assertFalse(defaults_path[0].exists())

    def test_refuses_to_overwrite_existing_dump(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "backup.sql"
            destination.write_text("keep", encoding="utf-8")
            with self.assertRaises(FileExistsError):
                wms_backup.create_sql_dump(make_config(Path(directory)), destination)
            self.assertEqual(destination.read_text(encoding="utf-8"), "keep")


class CsvExportTests(unittest.TestCase):
    def test_exports_escaped_tsv_as_csv_and_preserves_null_as_empty(self):
        with tempfile.TemporaryDirectory() as directory:
            config = make_config(Path(directory))
            destination = Path(directory) / "table.csv"
            captured_defaults: list[Path] = []

            def run(command, **kwargs):
                captured_defaults.append(Path(command[1].split("=", 1)[1]))
                kwargs["stdout"].write(
                    "id\tcomment\toptional\n"
                    "1\tcomma, quote \" and tab\\tinside\t\\N\n"
                    "2\tline one\\nline two\tvalue\n"
                )
                return CompletedProcess(command, 0, stderr="")

            with patch.object(wms_backup.shutil, "which", return_value="mysql"), patch.object(
                wms_backup.subprocess, "run", side_effect=run
            ):
                result = wms_backup.export_table_csv(config, "inventory", destination)

            with result.open("r", encoding="utf-8", newline="") as source:
                rows = list(csv.reader(source))
            self.assertEqual(
                rows,
                [
                    ["id", "comment", "optional"],
                    ["1", 'comma, quote " and tab\tinside', ""],
                    ["2", "line one\nline two", "value"],
                ],
            )
            self.assertFalse(captured_defaults[0].exists())

    def test_rejects_unsafe_table_name_before_invoking_mysql(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(wms_backup.shutil, "which", return_value="mysql"), patch.object(
                wms_backup.subprocess, "run"
            ) as run:
                with self.assertRaisesRegex(ValueError, "Nom de table invalide"):
                    wms_backup.export_table_csv(
                        make_config(Path(directory)), "items; DROP TABLE users"
                    )
            run.assert_not_called()

    def test_export_failure_does_not_leave_partial_csv(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "table.csv"
            config = make_config(Path(directory))

            def run(command, **_kwargs):
                return CompletedProcess(command, 1, stderr="unknown table")

            with patch.object(wms_backup.shutil, "which", return_value="mysql"), patch.object(
                wms_backup.subprocess, "run", side_effect=run
            ):
                with self.assertRaisesRegex(RuntimeError, "unknown table"):
                    wms_backup.export_table_csv(config, "inventory", destination)

            self.assertFalse(destination.exists())


if __name__ == "__main__":
    unittest.main()
