import csv
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

import audit_obsolescence as audit


class ProductMatchingTests(unittest.TestCase):
    def test_maps_common_os_names(self):
        self.assertEqual(audit.product_for_os("Ubuntu Server"), "ubuntu")
        self.assertEqual(audit.product_for_os("Red Hat Enterprise Linux"), "rhel")
        self.assertEqual(audit.product_for_os("Windows Server 2022"), "windows-server")
        self.assertIsNone(audit.product_for_os("Linux"))

    def test_matches_cycle_and_patch_version(self):
        releases = [{"cycle": "22.04", "eol": "2027-06-01"}]
        self.assertEqual(audit.match_release("22.04", releases), releases[0])
        self.assertEqual(audit.match_release("22.04.5", releases), releases[0])

    def test_rejects_ambiguous_windows_version(self):
        releases = [
            {"cycle": "11-24h2-e", "eol": "2027-10-12"},
            {"cycle": "11-24h2-w", "eol": "2026-10-13"},
        ]
        with self.assertRaisesRegex(ValueError, "ambiguë"):
            audit.match_release("11", releases)


class EolStatusTests(unittest.TestCase):
    def test_classifies_eol_dates(self):
        today = date(2026, 1, 1)
        self.assertEqual(
            audit.eol_status("2025-12-31", today),
            ("2025-12-31", "Obsolète"),
        )
        self.assertEqual(
            audit.eol_status("2026-02-01", today),
            ("2026-02-01", "Fin de support sous 90 jours"),
        )
        self.assertEqual(
            audit.eol_status(False, today),
            ("", "Aucune date de fin de vie communiquée"),
        )


class InventoryTests(unittest.TestCase):
    def test_loads_inventory_and_rejects_invalid_ip(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "inventory.csv"
            path.write_text(
                "ip,hostname,os,version\n192.0.2.4,srv-test,Ubuntu,22.04.5\n",
                encoding="utf-8",
            )
            self.assertEqual(audit.load_inventory(path)[0]["version"], "22.04.5")
            path.write_text("ip,os,version\nbad-ip,Ubuntu,22.04\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Adresse IP invalide"):
                audit.load_inventory(path)

    def test_report_uses_one_api_fetch_per_product(self):
        releases = [{"cycle": "22.04", "eol": "2027-06-01"}]
        inventory = [
            {"ip": "192.0.2.1", "hostname": "a", "os": "Ubuntu", "version": "22.04"},
            {"ip": "192.0.2.2", "hostname": "b", "os": "Ubuntu", "version": "22.04.5"},
        ]
        with patch.object(audit, "fetch_releases", return_value=releases) as fetch:
            result = audit.create_report(inventory, date(2026, 1, 1))
        fetch.assert_called_once_with("ubuntu")
        self.assertEqual([row["status"] for row in result], ["Support actif"] * 2)

    def test_report_marks_ambiguous_version_without_guessing(self):
        releases = [
            {"cycle": "11-24h2-e", "eol": "2027-10-12"},
            {"cycle": "11-24h2-w", "eol": "2026-10-13"},
        ]
        inventory = [
            {"ip": "192.0.2.1", "hostname": "", "os": "Windows 11", "version": "11"}
        ]
        with patch.object(audit, "fetch_releases", return_value=releases):
            result = audit.create_report(inventory, date(2026, 1, 1))
        self.assertEqual(result[0]["status"], "Version ambiguë")
        self.assertEqual(result[0]["eol_date"], "")

    def test_scan_fingerprint_uses_ttl_heuristic(self):
        with patch.object(audit, "ping_ttl", return_value=64), patch.object(
            audit, "port_is_open", side_effect=lambda _ip, port, _timeout: port == 22
        ):
            result = audit.fingerprint_host("192.0.2.10", 0.1)
        self.assertEqual(result["os"], "Linux/Unix (estimé)")
        self.assertEqual(result["confidence"], "Faible")
        self.assertEqual(result["open_ports"], "22")

    def test_scan_uses_common_ports_when_ping_is_blocked(self):
        with patch.object(audit, "ping_ttl", return_value=None), patch.object(
            audit, "port_is_open", side_effect=lambda _ip, port, _timeout: port == 445
        ):
            result = audit.fingerprint_host("192.0.2.10", 0.1)
        self.assertEqual(result["os"], "Windows (estimé)")
        self.assertEqual(result["confidence"], "Faible")

    def test_scan_rejects_ranges_over_the_host_limit(self):
        with self.assertRaisesRegex(ValueError, "limite"):
            audit.scan_network("10.0.0.0/8", timeout=0.1, max_hosts=4096)


if __name__ == "__main__":
    unittest.main()
