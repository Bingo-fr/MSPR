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


if __name__ == "__main__":
    unittest.main()
