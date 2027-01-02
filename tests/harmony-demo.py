"""Check the offline demo analyzer with synthetic Control Tower exports."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


TOOL = Path(__file__).resolve().parents[1] / "skills/harmony-reports/scripts/demo.py"
PRIVATE = "do-not-export-this"


def export(*failed, full=True):
    instances = {}
    for iid in ("demo01", "demo02", "demo03", "gt"):
        cases = {str(n): {"ok": True} for n in range(1, 12 if iid == "demo01" else 8)} if full else {}
        instances[iid] = dict(scenarios=cases, base_url="https://" + PRIVATE, backend_version=PRIVATE,
                              timings={"document": 0.01, "dashboard": 1.2, "status": 0.2, "other": PRIVATE})
    failures = []
    for iid, n in failed:
        instances[iid]["scenarios"][n] = dict(ok=False, detail=PRIVATE)
        failures.append(dict(instance=iid, scenario=n, detail=PRIVATE))
    return dict(exitstatus=int(bool(failed)), failures=failures, instances=instances)


class DemoResults(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.run_dir = self.root / PRIVATE
        self.run_dir.mkdir()
        self.results = self.run_dir / "results.json"
        self.rerun = self.run_dir / "rerun"

    def analyze(self, path=None, invalid=False):
        result = subprocess.run([sys.executable, TOOL, path or self.run_dir], timeout=5,
                                capture_output=True, text=True)
        self.assertNotIn(PRIVATE, result.stdout + result.stderr)
        self.assertEqual(result.returncode, 2 if invalid else 0, result.stderr)
        if invalid:
            self.assertEqual(result.stdout, "")
            self.assertNotIn("Traceback", result.stderr)
        else:
            return json.loads(result.stdout)

    def test_completed_run_shares_only_known_cases_and_timings(self):
        run = export()
        run["instances"]["demo01"]["scenarios"]["info"] = dict(ok=True, detail=PRIVATE)
        self.results.write_text(json.dumps(run))
        (self.run_dir / "pytest.log").write_text(PRIVATE)
        result = self.analyze()
        self.assertEqual(result["status"], "pass")
        self.assertIsNone(result["rerun"])
        self.assertEqual(sum(len(i["scenarios"]) for i in result["instances"].values()), 32)
        self.assertEqual(result["instances"]["gt"]["timings"], dict(document=0.01, status=0.2, dashboard=1.2))

    def test_utc_timestamp_and_retry_order(self):
        run = dict(export(), started_at="2027-01-02T00:15:00+01:00")
        self.results.write_text(json.dumps(run))
        self.assertEqual(self.analyze()["started_at"], "2027-01-01T23:15:00+00:00")
        self.rerun.mkdir()
        for stamp in ("2027-01-01T23:14:00+00:00", "2027-01-02T00:00:00", PRIVATE):
            (self.rerun / "results.json").write_text(json.dumps(dict(run, started_at=stamp)))
            self.analyze(invalid=True)

    def test_matches_each_failure_to_the_same_instance_and_scenario(self):
        self.results.write_text(json.dumps(export(("demo01", "11"), ("gt", "2"), ("demo03", "2"))))
        retry = export(("gt", "2"), ("demo02", "1"), full=False)
        retry["instances"]["demo01"]["scenarios"]["11"] = dict(ok=True)
        self.rerun.mkdir()
        (self.rerun / "results.json").write_text(json.dumps(retry))
        result = self.analyze()
        self.assertEqual(result["status"], "fail")
        rows = result["instances"]
        self.assertEqual(rows["demo01"]["scenarios"]["11"], "flaky")
        self.assertEqual(rows["gt"]["scenarios"]["2"], "persistent")
        self.assertEqual(rows["demo03"]["scenarios"]["2"], "unconfirmed")
        self.assertEqual(rows["demo02"]["scenarios"]["1"], "rerun_failed")

    def test_interrupted_retry_keeps_the_original_failure_and_timings(self):
        self.results.write_text(json.dumps(export(("gt", "2"))))
        self.rerun.mkdir()
        result = self.analyze()
        self.assertEqual(result["status"], "fail")
        self.assertIsNone(result["rerun"])
        self.assertEqual(result["instances"]["gt"]["scenarios"]["2"], "unconfirmed")
        self.assertEqual(result["instances"]["gt"]["timings"]["dashboard"], 1.2)

    def test_one_successful_retry_does_not_turn_the_run_green(self):
        self.results.write_text(json.dumps(export(("gt", "1"))))
        self.rerun.mkdir()
        retry = export(full=False)
        retry["instances"]["gt"]["scenarios"]["1"] = dict(ok=True)
        for code, status, outcome in ((0, "pass", "flaky"), (3, "runner_failed", "unconfirmed"),
                                      (None, "incomplete", "unconfirmed")):
            retry["exitstatus"] = code
            if code is None:
                del retry["exitstatus"]
            (self.rerun / "results.json").write_text(json.dumps(retry))
            result = self.analyze()
            self.assertNotEqual(result["status"], "pass")
            self.assertEqual(result["rerun"], status)
            self.assertEqual(result["instances"]["gt"]["scenarios"]["1"], outcome)

    def test_absent_results_and_runner_errors_never_pass(self):
        run = export()
        del run["instances"]["gt"]
        self.results.write_text(json.dumps(run))
        self.assertEqual(self.analyze()["instances"]["gt"]["scenarios"]["1"], "unknown")
        self.assertEqual(self.analyze()["status"], "incomplete")
        run = export()
        del run["exitstatus"]
        self.results.write_text(json.dumps(run))
        self.assertEqual(self.analyze()["status"], "incomplete")
        for code in (1, 5):
            run["exitstatus"] = code
            self.results.write_text(json.dumps(run))
            self.assertEqual(self.analyze()["status"], "runner_failed")

    def test_rejects_malformed_or_oversized_input(self):
        run = export()
        run["instances"]["gt"]["scenarios"]["1"]["ok"] = 1
        for raw in ("{", "x" * 2_000_001, json.dumps(run), json.dumps(dict(export(), exitstatus=False)),
                    json.dumps(dict(export(), failures={})), json.dumps(dict(export(), instances={PRIVATE: {}})),
                    '{"exitstatus":1,' + json.dumps(export())[1:]):
            self.results.write_text(raw)
            self.analyze(invalid=True)
        self.results.write_text(json.dumps(export()))
        self.rerun.mkdir()
        (self.rerun / "results.json").write_text("null")
        self.analyze(invalid=True)

    def test_contradictory_retry_does_not_clear_a_failure(self):
        run = export(("demo01", "3"))
        self.results.write_text(json.dumps(run))
        self.rerun.mkdir()
        run["instances"]["demo01"]["scenarios"]["3"]["ok"] = True
        run["exitstatus"] = 0
        (self.rerun / "results.json").write_text(json.dumps(run))
        self.analyze(invalid=True)

    def test_never_follows_links_or_reads_pipes(self):
        other = self.root / "other"
        other.mkdir()
        (other / "results.json").write_text(json.dumps(export()))
        link = self.root / "link"
        link.symlink_to(other)
        self.analyze(link, invalid=True)
        self.results.symlink_to(other / "results.json")
        self.analyze(invalid=True)
        self.results.unlink()
        os.mkfifo(self.results)
        self.analyze(invalid=True)
        self.results.unlink()
        self.results.write_text(json.dumps(export()))
        self.rerun.symlink_to(other)
        self.analyze(invalid=True)
        self.rerun.unlink()
        self.rerun.mkdir()
        retry = self.rerun / "results.json"
        retry.symlink_to(self.root / "missing")
        self.analyze(invalid=True)
        retry.unlink()
        os.mkfifo(retry)
        self.analyze(invalid=True)


if __name__ == "__main__":
    unittest.main()
