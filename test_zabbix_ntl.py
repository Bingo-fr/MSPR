"""Tests unitaires pour les sondes Zabbix Agent 2 et le provisionneur API Zabbix 8.0 NTL."""

from __future__ import annotations

import gzip
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest

from infra.zabbix import ntl_zabbix_probe as probe
from infra.zabbix import provision_zabbix_ntl as prov


class ZabbixProbeTests(unittest.TestCase):
    """Vérifie les sorties JSON sur une ligne destinées aux UserParameters Zabbix."""

    def test_probe_diagnostic_local_includes_flat_metrics(self) -> None:
        report = probe.probe_diagnostic_local()
        self.assertIn(report["status"], {"ok", "warning", "critical", "degraded", "error"})
        self.assertIn("metrics_flat", report)
        flat = report["metrics_flat"]
        for key in (
            "cpu_percent",
            "memory_used_percent",
            "disk_used_percent",
            "uptime_seconds",
            "services_total",
        ):
            self.assertIn(key, flat)

    def test_probe_audit_eol_detects_ntl_obsolete_assets(self) -> None:
        report = probe.probe_audit_eol()
        self.assertEqual(report["module"], "audit_obsolescence")
        self.assertEqual(report["status"], "critical")
        self.assertEqual(report["exit_code"], 2)
        self.assertEqual(report["summary"]["total"], 14)
        self.assertGreaterEqual(report["summary"]["obsolete"], 10)
        self.assertTrue(any("ESXI-LILLE-01" in h for h in report["obsolete_hosts"]))

    def test_probe_backup_status_validates_sha256_and_missing_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bkp_dir = Path(tmp)
            empty_res = probe.probe_backup_status(backup_dir_override=bkp_dir)
            self.assertEqual(empty_res["status"], "critical")
            self.assertEqual(empty_res["backup_found"], 0)

            dump_file = bkp_dir / "ntl_wms_20261202T120000Z.sql.gz"
            with gzip.open(dump_file, "wb") as gz:
                gz.write(b"-- SQL dump WMS test\nSELECT 1;\n")
            digest = hashlib.sha256(dump_file.read_bytes()).hexdigest()
            (bkp_dir / f"{dump_file.name}.sha256").write_text(
                f"{digest}  {dump_file.name}\n",
                encoding="utf-8",
            )

            ok_res = probe.probe_backup_status(backup_dir_override=bkp_dir)
            self.assertEqual(ok_res["status"], "ok")
            self.assertEqual(ok_res["exit_code"], 0)
            self.assertEqual(ok_res["backup_found"], 1)
            self.assertEqual(ok_res["sha256_valid"], 1)

            # Simule une corruption du fichier .sha256
            (bkp_dir / f"{dump_file.name}.sha256").write_text(
                f"{'0' * 64}  {dump_file.name}\n",
                encoding="utf-8",
            )
            bad_res = probe.probe_backup_status(backup_dir_override=bkp_dir)
            self.assertEqual(bad_res["status"], "critical")
            self.assertEqual(bad_res["exit_code"], 2)
            self.assertEqual(bad_res["sha256_valid"], 0)


class _MockZabbixState:
    def __init__(self) -> None:
        self.calls: list[tuple[str, object, str | None]] = []
        self.next_id = 100
        self.hosts: dict[str, dict[str, object]] = {
            "Zabbix server": {
                "hostid": "10084",
                "host": "Zabbix server",
                "name": "Zabbix server",
                "hostgroups": [{"groupid": "4"}],
                "parentTemplates": [{"templateid": "10001"}],
            }
        }

    def alloc_id(self) -> str:
        self.next_id += 1
        return str(self.next_id)


class ProvisionerTests(unittest.TestCase):
    """Teste de bout en bout le provisionneur JSON-RPC Zabbix 8.0 avec un serveur HTTP simulé."""

    def test_full_provisioning_and_ip_override_against_mock_zabbix8(self) -> None:
        state = _MockZabbixState()

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:  # noqa: A003
                return

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                method = payload["method"]
                params = payload["params"]
                auth_hdr = self.headers.get("Authorization")
                state.calls.append((method, params, auth_hdr))

                if method == "apiinfo.version":
                    result: object = "8.0.0"
                elif method == "user.login":
                    result = "tok_test_80"
                elif method in {"hostgroup.get", "templategroup.get", "item.get", "trigger.get", "service.get", "dashboard.get"}:
                    result = []
                elif method in {"hostgroup.create", "templategroup.create"}:
                    result = {"groupids": [state.alloc_id()]}
                elif method == "template.get":
                    flt = params.get("filter", {})
                    if flt.get("host") == ["Template App NTL-SysToolbox"]:
                        result = []
                    else:
                        result = [
                            {"templateid": "10001", "name": "Linux by Zabbix agent", "host": "Linux by Zabbix agent"},
                            {"templateid": "10050", "name": "ICMP Ping", "host": "ICMP Ping"},
                        ]
                elif method == "template.create":
                    result = {"templateids": ["20001"]}
                elif method == "item.create":
                    result = {"itemids": [state.alloc_id()]}
                elif method == "trigger.create":
                    result = {"triggerids": [state.alloc_id()]}
                elif method == "host.get":
                    # Vérifie que selectGroups obsolète n'est jamais utilisé sur Zabbix 8.0
                    if "selectGroups" in params:
                        self._send_json({"jsonrpc": "2.0", "error": {"code": -32602, "message": "Invalid params", "data": "selectGroups removed"}, "id": payload["id"]})
                        return
                    wanted = set(params.get("filter", {}).get("host", []))
                    result = [h for k, h in state.hosts.items() if k in wanted]
                elif method == "host.create":
                    hid = state.alloc_id()
                    state.hosts[params["host"]] = {
                        "hostid": hid,
                        "host": params["host"],
                        "status": str(params.get("status", 1)),
                        "interfaces": [
                            {"interfaceid": state.alloc_id(), **params["interfaces"][0]}
                        ],
                    }
                    result = {"hostids": [hid]}
                elif method == "host.update":
                    result = {"hostids": [params["hostid"]]}
                elif method == "service.create":
                    result = {"serviceids": [state.alloc_id()]}
                elif method == "dashboard.create":
                    result = {"dashboardids": ["30001"]}
                else:
                    result = {}

                self._send_json({"jsonrpc": "2.0", "result": result, "id": payload["id"]})

            def _send_json(self, obj: dict[str, object]) -> None:
                raw = json.dumps(obj).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        server = HTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            api_url = f"http://127.0.0.1:{port}/api_jsonrpc.php"
            rc = prov.main(["--api-url", api_url, "--set-host-ip", "WMS-DB=10.5.100.210"])
            self.assertEqual(rc, 0)
            self.assertIn("WMS-DB", state.hosts)
            wms = state.hosts["WMS-DB"]
            self.assertEqual(wms["status"], "0")
            self.assertEqual(wms["interfaces"][0]["ip"], "10.5.100.210")  # type: ignore[index]

            # Vérifie l'en-tête Bearer sur tous les appels authentifiés
            authed = [hdr for m, _, hdr in state.calls if m not in {"apiinfo.version", "user.login"}]
            self.assertTrue(all(h == "Bearer tok_test_80" for h in authed))
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
