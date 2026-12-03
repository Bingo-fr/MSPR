import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ntl_toolbox import cli, config


class ToolboxConfigAndCliTests(unittest.TestCase):
    def test_load_config_applies_dotenv_and_masks_passwords(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            dotenv = Path(tmpdir) / ".env"
            dotenv.write_text(
                "NTL_AD_DOMAIN=NordTransit.lan\n"
                "NTL_DB_BACKUP_PASSWORD=super_secret_backup\n"
                "NTL_DB_DIAG_PASSWORD=super_secret_diag\n",
                encoding="utf-8",
            )
            with patch.dict(os.environ, {}, clear=False):
                for key in ("NTL_MYSQL_PASSWORD", "NTL_DB_PASSWORD", "NTL_DB_BACKUP_PASSWORD", "NTL_DB_DIAG_PASSWORD", "NTL_AD_DOMAIN"):
                    os.environ.pop(key, None)
                cfg = config.load_config(dotenv_path=dotenv)
                self.assertEqual(cfg["ad_dns"]["domain"], "NordTransit.lan")
                self.assertEqual(cfg["mysql"]["database"], "wms")
                self.assertEqual(cfg["mysql"]["password"], "super_secret_backup")
                self.assertEqual(cfg["mysql"]["diag_password"], "super_secret_diag")
                clean = cli.sanitized_config(cfg)
                self.assertEqual(clean["mysql"]["password"], "***")
                self.assertEqual(clean["mysql"]["diag_password"], "***")
                self.assertNotIn("super_secret_backup", json.dumps(clean))
                self.assertNotIn("super_secret_diag", json.dumps(clean))

    def test_main_config_check_outputs_valid_json(self):
        out = io.StringIO()
        with patch.object(cli.sys, "stdout", out):
            code = cli.main(["config-check"])
        self.assertEqual(code, 0)
        parsed = json.loads(out.getvalue())
        self.assertEqual(parsed["ad_dns"]["domain"], "NordTransit.lan")

    def test_main_routes_audit_versions_subcommand(self):
        out = io.StringIO()
        with patch.object(sys_stdout := cli.sys, "stdout", out):
            code = cli.main(["audit", "versions", "--os", "ESXi", "--offline"])
        self.assertEqual(code, 0)
        parsed = json.loads(out.getvalue())
        self.assertEqual(parsed["product"], "esxi")


if __name__ == "__main__":
    unittest.main()
