import gzip
import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from backup import wms_backup


class BackupSecurityAndIntegrityTests(unittest.TestCase):
    def test_validate_identifier_rejects_sql_injection(self):
        self.assertEqual(wms_backup.validate_identifier("commandes_2026"), "commandes_2026")
        for bad in ("", "users; DROP TABLE users;--", "table name", "a-b", "a.b"):
            with self.assertRaises(ValueError):
                wms_backup.validate_identifier(bad)

    def test_sha256_file_writes_matching_checksum(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            sample = Path(tmpdir) / "sample.sql"
            sample.write_bytes(b"SELECT 1;\n")
            digest = wms_backup.sha256_file(sample)
            self.assertEqual(digest, hashlib.sha256(b"SELECT 1;\n").hexdigest())
            checksum_file = Path(tmpdir) / "sample.sql.sha256"
            self.assertTrue(checksum_file.is_file())
            self.assertIn(digest, checksum_file.read_text(encoding="utf-8"))

    def test_backup_returns_unknown_without_credentials(self):
        report = wms_backup.backup_mysql_sql("192.168.10.21", 3306, "wms_ntl", "", "")
        self.assertEqual(report["status"], "unknown")
        self.assertEqual(report["exit_code"], 3)

    def test_backup_sql_with_mocked_mysqldump_and_gzip(self):
        def fake_dump(_bin, _host, _port, _db, _user, _pwd, sql_path: Path, timeout=300):
            sql_path.write_text("CREATE TABLE t(id INT);\nINSERT INTO t VALUES (1);\n", encoding="utf-8")

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.object(wms_backup.shutil, "which", return_value="/usr/bin/mysqldump"), patch.object(
                wms_backup, "_dump_with_mysqldump", side_effect=fake_dump
            ):
                report = wms_backup.backup_mysql_sql(
                    "192.168.10.21", 3306, "wms_ntl", "wms_backup", "secret", output_dir=tmpdir, compress=True
                )
            self.assertEqual(report["status"], "ok")
            self.assertEqual(report["exit_code"], 0)
            gz_file = Path(report["result"]["file"])
            self.assertTrue(gz_file.name.endswith(".sql.gz"))
            self.assertTrue(gz_file.is_file())
            with gzip.open(gz_file, "rt", encoding="utf-8") as f:
                self.assertIn("CREATE TABLE t", f.read())

    def test_export_table_csv_utf8_bom_and_table_existence_check(self):
        cursor = MagicMock()
        cursor.fetchall.side_effect = [
            [("articles",), ("commandes",)],
            [(1, "Palette Euro", 120), (2, "Carton Renforcé", 45)],
        ]
        cursor.description = [("id",), ("libelle",), ("stock",)]
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value = cursor

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.object(wms_backup, "_connect_mysql", return_value=conn):
                report = wms_backup.export_table_csv(
                    "192.168.10.21", 3306, "wms_ntl", "wms_backup", "secret", "articles", output_dir=tmpdir
                )
            self.assertEqual(report["status"], "ok")
            self.assertEqual(report["result"]["row_count"], 2)
            csv_file = Path(report["result"]["file"])
            raw_bytes = csv_file.read_bytes()
            self.assertTrue(raw_bytes.startswith(b"\xef\xbb\xbf"))
            text = raw_bytes.decode("utf-8-sig")
            self.assertIn("id;libelle;stock", text)
            self.assertIn("Carton Renforcé", text)

    def test_export_table_csv_rejects_unknown_table(self):
        cursor = MagicMock()
        cursor.fetchall.return_value = [("articles",)]
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value = cursor

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.object(wms_backup, "_connect_mysql", return_value=conn):
                report = wms_backup.export_table_csv(
                    "192.168.10.21", 3306, "wms_ntl", "wms_backup", "secret", "inexistante", output_dir=tmpdir
                )
        self.assertEqual(report["status"], "critical")
        self.assertEqual(report["exit_code"], 2)
        self.assertIn("introuvable", report["error"])

    def test_backup_sql_pymysql_fallback_when_mysqldump_missing(self):
        cursor = MagicMock()
        cursor.fetchall.side_effect = [
            [("expeditions", "BASE TABLE")],
            [(1, "EXP-2026-1001", "L'entrepôt")],
        ]
        cursor.fetchone.return_value = ("expeditions", "CREATE TABLE `expeditions` (`id` INT)")
        cursor.description = [("id",), ("reference",), ("note",)]
        conn = MagicMock()
        conn.cursor.return_value.__enter__.return_value = cursor

        with tempfile.TemporaryDirectory() as tmpdir:
            with patch.object(wms_backup.shutil, "which", return_value=None), patch.object(
                wms_backup, "_connect_mysql", return_value=conn
            ):
                report = wms_backup.backup_mysql_sql(
                    "192.168.10.21", 3306, "ntl_wms", "ntl_toolbox", "secret", output_dir=tmpdir, compress=False
                )
            self.assertEqual(report["status"], "ok")
            self.assertEqual(report["result"]["method"], "pymysql")
            sql_text = Path(report["result"]["file"]).read_text(encoding="utf-8")
            self.assertIn("CREATE TABLE `expeditions`", sql_text)
            self.assertIn("L''entrepôt", sql_text)


if __name__ == "__main__":
    unittest.main()
