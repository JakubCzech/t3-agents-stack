"""Verify Harmony report history using private temporary archives."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import os
import sys
import tempfile
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/harmony-reports/scripts"))
import reports


OK = "<!-- alert: nie -->\n# Przegląd\nBez zmian.\n".encode()
ALERT = b"<!-- alert: tak -->\n# Missing data\n"


class Archive(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "reports"

    def test_comparisons_are_independent_across_jobs(self):
        self.assertEqual(reports.archive(self.root, "fleet", "latest"), {"id": "none"})
        self.assertFalse(self.root.exists())
        first = reports.archive(self.root, "fleet", "save", "none", OK)
        saved = Path(first["path"])
        self.assertEqual(saved.read_bytes(), OK)
        self.assertEqual(saved.stat().st_mode & 0o077, 0)
        self.assertEqual(saved.parent.stat().st_mode & 0o077, 0)
        self.assertEqual(reports.archive(self.root, "demo", "history"), [])
        reports.archive(self.root, "demo", "save", "none", OK)
        last = reports.archive(self.root, "fleet", "save", first["id"], ALERT)
        self.assertEqual(reports.archive(self.root, "fleet", "latest"),
                         dict(id=last["id"], alert=True, report=ALERT.decode()))
        self.assertEqual(reports.archive(self.root, "fleet", "history"),
                         [dict(id=last["id"], alert=True), dict(id=first["id"], alert=False)])

    def test_two_writers_cannot_publish_against_the_same_baseline(self):
        def save(data):
            try:
                return reports.archive(self.root, "audit", "save", "none", data)["id"]
            except ValueError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            ids = list(pool.map(save, (ALERT, OK)))
        self.assertEqual(ids.count(None), 1)
        self.assertEqual([e.name for e in (self.root / "audit/reports").iterdir()], list(filter(None, ids)))

    def test_invalid_input_never_replaces_the_baseline(self):
        first = reports.archive(self.root, "fleet", "save", "none", OK)
        for data in (b"", b"# no alert", b"<!-- alert: tak -->\n", OK + b"\0", OK + b"\xff", OK * 9000):
            with self.assertRaises(ValueError):
                reports.archive(self.root, "fleet", "save", first["id"], data)
        self.assertEqual(reports.archive(self.root, "fleet", "latest")["id"], first["id"])

    def test_an_unreadable_report_is_visible_but_cannot_be_a_baseline(self):
        first = reports.archive(self.root, "fleet", "save", "none", ALERT)
        last = reports.archive(self.root, "fleet", "save", first["id"], OK)
        Path(last["path"]).write_bytes(b"invalid")
        self.assertEqual(reports.archive(self.root, "fleet", "history"),
                         [dict(id=last["id"], alert=None, error="unreadable"),
                          dict(id=first["id"], alert=True)])
        with self.assertRaises(ValueError):
            reports.archive(self.root, "fleet", "latest")
        with self.assertRaises(ValueError):
            reports.archive(self.root, "fleet", "save", last["id"], ALERT)

    def test_rejects_public_directories_links_and_special_files(self):
        self.root.mkdir()
        self.root.chmod(0o755)
        with self.assertRaises(ValueError):
            reports.archive(self.root, "fleet", "history")
        self.root.chmod(0o700)
        (self.root / "fleet").symlink_to(self.root)
        with self.assertRaises(OSError):
            reports.archive(self.root, "fleet", "save", "none", ALERT)
        first = reports.archive(self.root, "demo", "save", "none", OK)
        path = Path(first["path"])
        path.unlink()
        path.symlink_to(self.root / "other")
        with self.assertRaises(OSError):
            reports.archive(self.root, "demo", "latest")
        path.unlink()
        os.mkfifo(path)
        with self.assertRaises(ValueError):
            reports.archive(self.root, "demo", "latest")


if __name__ == "__main__":
    unittest.main()
