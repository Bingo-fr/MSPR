import io
import json
import unittest
from unittest.mock import patch

from diagnostic import cli, core, metrics, services


class ServiceParsingTests(unittest.TestCase):
    def test_summarizes_windows_service_states(self):
        output = """SERVICE_NAME: Alpha
        STATE              : 4  RUNNING
        SERVICE_NAME: Beta
        STATE              : 1  STOPPED
        """
        result = services._summarize(services._parse_windows_services(output))
        self.assertEqual((result["total"], result["running"], result["stopped"]), (2, 1, 1))

    def test_summarizes_linux_service_states(self):
        output = """cron.service loaded active running Cron service
cups.service loaded inactive dead CUPS scheduler
"""
        result = services._summarize(services._parse_linux_services(output))
        self.assertEqual((result["total"], result["running"], result["stopped"]), (2, 1, 1))

    def test_fails_when_no_services_are_returned(self):
        with self.assertRaisesRegex(RuntimeError, "Aucun service"):
            services._summarize([])


class MetricTests(unittest.TestCase):
    def test_keeps_metric_errors_in_the_result(self):
        with patch.object(metrics, "_cpu_percent", return_value=(23.5, "percent")), patch.object(
            metrics, "_memory", side_effect=RuntimeError("memory unavailable")
        ):
            result = metrics.collect_metrics(["cpu", "memory"])
        self.assertEqual(result[0]["status"], "ok")
        self.assertEqual(result[0]["value"], 23.5)
        self.assertEqual(result[1]["status"], "error")
        self.assertEqual(result[1]["error"], "memory unavailable")

    def test_rejects_unknown_metric_names(self):
        with self.assertRaisesRegex(ValueError, "inconnue"):
            metrics.collect_metrics(["temperature"])


class ReportAndCliTests(unittest.TestCase):
    def test_report_marks_partial_failure_as_degraded(self):
        metric_result = [{"name": "cpu", "status": "ok", "value": 10.0, "unit": "percent", "error": None}]
        with patch.object(core, "collect_services", side_effect=RuntimeError("permission denied")), patch.object(
            core, "collect_metrics", return_value=metric_result
        ):
            report = core.collect_report(metrics=["cpu"])
        self.assertEqual(report["schema_version"], "1.0")
        self.assertEqual(report["status"], "degraded")
        self.assertEqual(report["checks"][0]["error"], "permission denied")
        self.assertTrue(report["generated_at"].endswith("Z"))

    def test_json_output_is_utf8_friendly_and_valid(self):
        from diagnostic.output import render_json

        encoded = render_json({"message": "diagnostic prêt"})
        self.assertEqual(json.loads(encoded)["message"], "diagnostic prêt")
        self.assertIn("diagnostic prêt", encoded)

    def test_cli_writes_json_to_stdout(self):
        report = {"schema_version": "1.0", "status": "ok", "checks": []}
        output = io.StringIO()
        with patch.object(cli, "collect_report", return_value=report), patch.object(cli.sys, "stdout", output):
            result = cli.main(["--no-services", "--metrics", "cpu"])
        self.assertEqual(result, 0)
        self.assertEqual(json.loads(output.getvalue()), report)


class RemoteAndThresholdTests(unittest.TestCase):
    def test_thresholds_mark_high_cpu_as_critical(self):
        metric_result = [{"name": "cpu", "status": "ok", "value": 97.5, "unit": "percent", "error": None}]
        with patch.object(core, "collect_metrics", return_value=metric_result):
            report = core.collect_report(
                metrics=["cpu"],
                include_services=False,
                thresholds={"cpu_warn": 80.0, "cpu_crit": 95.0},
            )
        self.assertEqual(report["status"], "critical")
        self.assertEqual(report["exit_code"], 2)
        self.assertEqual(report["checks"][0]["status"], "critical")

    def test_write_json_creates_parent_directories(self):
        import tempfile
        from pathlib import Path
        from diagnostic.output import write_json

        with tempfile.TemporaryDirectory() as tmpdir:
            target = Path(tmpdir) / "nested" / "sub" / "report.json"
            write_json(target, {"status": "ok"})
            self.assertTrue(target.is_file())
            self.assertEqual(json.loads(target.read_text(encoding="utf-8"))["status"], "ok")

    def test_check_ad_dns_ok_when_ports_and_dns_succeed(self):
        from diagnostic import remote

        with patch.object(
            remote, "check_tcp_port", return_value={"port": 53, "open": True, "latency_ms": 1.2, "error": None}
        ), patch.object(
            remote,
            "resolve_dns",
            return_value={"domain": "NordTransit.lan", "ok": True, "a_records": ["192.168.10.10"], "error": None},
        ):
            res = remote.check_ad_dns("192.168.10.10", "NordTransit.lan", ports=[53, 88, 389, 445])
        self.assertEqual(res["status"], "ok")
        self.assertIsNone(res["error"])

    def test_check_mysql_critical_when_port_closed(self):
        from diagnostic import remote

        with patch.object(
            remote, "check_tcp_port", return_value={"port": 3306, "open": False, "latency_ms": None, "error": "refused"}
        ):
            res = remote.check_mysql("192.168.10.21", 3306, "wms_ntl", "wms_backup", "secret")
        self.assertEqual(res["status"], "critical")

    def test_check_winrm_unknown_without_credentials(self):
        from diagnostic import remote

        res = remote.check_windows_winrm("192.168.10.10", "", "")
        self.assertEqual(res["status"], "unknown")

    def test_check_ubuntu_ssh_unknown_without_credentials(self):
        from diagnostic import remote

        res = remote.check_ubuntu_ssh("192.168.10.21", "", "")
        self.assertEqual(res["status"], "unknown")

    def test_ubuntu_probe_code_executes_cleanly_on_linux(self):
        import platform
        import subprocess
        import sys
        from diagnostic import remote

        if platform.system() != "Linux":
            self.skipTest("Test probe Linux uniquement")
        code = remote.build_ubuntu_probe_code(["ssh"])
        completed = subprocess.run(
            [sys.executable, "-"], input=code, capture_output=True, text=True, timeout=10, check=False
        )
        self.assertEqual(completed.returncode, 0, msg=completed.stderr)
        payload = json.loads(completed.stdout)
        self.assertIn("os_version", payload)
        self.assertIn("cpu_percent", payload)
        self.assertEqual(payload["services"][0]["name"], "ssh")

    def test_windows_payload_handles_single_disk_dict_and_stopped_service(self):
        from diagnostic import remote

        ps_single_item = {
            "os_version": "Windows Server 2022",
            "uptime_seconds": 3600,
            "cpu_percent": 15.0,
            "memory_used_percent": 40.0,
            "disks": {"device": "C:", "used_percent": 55.0},
            "services": {"name": "DNS", "status": "Stopped"},
        }
        status, alerts, normalized = remote._evaluate_windows_payload(ps_single_item)
        self.assertEqual(status, "critical")
        self.assertIsInstance(normalized["disks"], list)
        self.assertIsInstance(normalized["services"], list)
        self.assertTrue(any("DNS" in a for a in alerts))

    def test_sanitize_service_names_rejects_injection(self):
        from diagnostic import remote

        with self.assertRaises(ValueError):
            remote.build_ubuntu_probe_code(["ssh; id"])


if __name__ == "__main__":
    unittest.main()
