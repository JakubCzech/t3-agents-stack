"""Run agentctl new against an isolated template and project directory."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class NewInstance(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.instances = self.root / "instances"
        self.instances.mkdir()
        (self.instances / "example.env.template").write_text("INSTANCE=test\nT3_PORT=1\nPROJECTS_DIR=/default\n")
        shutil.copy2(Path(__file__).resolve().parents[1] / "agentctl", self.root)
        mkdir = self.root / "mkdir"
        mkdir.write_text('#!/bin/sh\ntest "$1" = -p && test "$2" != /home/dev/projects/unwritable || exit 1\n'
                         'exec /bin/mkdir -p "$FIXTURE_ROOT/projects/${2##*/}"\n')
        mkdir.chmod(0o700)

    def invoke(self, *args):
        return subprocess.run([self.root / "agentctl", *args], capture_output=True, timeout=10,
                              env={**os.environ, "PATH": str(self.root) + os.pathsep + os.environ["PATH"],
                                   "FIXTURE_ROOT": str(self.root)})

    def new(self, name, port):
        return self.invoke("new", name, port)

    def test_retired_service_is_ignored_even_with_legacy_settings(self):
        docker = self.root / "docker"
        docker.write_text('#!/bin/sh\ntouch "$FIXTURE_ROOT/docker-called"\n')
        docker.chmod(0o700)
        (self.root / "reviewer").mkdir()
        (self.root / "reviewer/reviewer.env").touch()
        result = self.invoke("list")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")
        self.assertNotIn(b"reviewer", self.invoke("--help").stdout)
        self.assertNotEqual(self.invoke("reviewer", "up", "-d").returncode, 0)
        (self.instances / "reviewer.env").touch()
        self.assertNotEqual(self.invoke("reviewer", "exec", "true").returncode, 0)
        self.assertFalse((self.root / "docker-called").exists())

    def test_list_reads_effective_literal_ports_even_if_engine_is_down(self):
        docker = self.root / "docker"
        docker.write_text("#!/bin/sh\nexit 1\n")
        docker.chmod(0o700)
        (self.instances / "work.env").write_text("T3_PORT=81\nexport T3_PORT = '00080' # actual\n")
        (self.instances / "second.env").write_text("T3_PORT=9000\n")
        result = self.invoke("list")
        self.assertNotEqual(result.returncode, 0)
        self.assertRegex(result.stdout, rb"work\s+port 80\s+engine unavailable")
        self.assertRegex(result.stdout, rb"second\s+port 9000\s+engine unavailable")
        self.assertEqual(self.new("spare", "81").returncode, 0)
        self.assertNotEqual(self.new("conflict", "80").returncode, 0)

    def test_refuses_unroutable_names_and_invalid_ports(self):
        for name, port in (("list", "1"), ("new", "2"), ("reviewer", "3"), ("z", "0"), ("z", "65536"),
                           ("z", "abc"), ("z", "9" * 50)):
            with self.subTest(name=name, port=port):
                self.assertNotEqual(self.new(name, port).returncode, 0)
        self.assertEqual(list(self.instances.glob("*.env")), [])

    def test_normalizes_decimal_ports_and_detects_existing_assignments(self):
        (self.instances / "other.env").write_text('export T3_PORT = "00080" # existing\n')
        self.assertNotEqual(self.new("clash", "080").returncode, 0)
        self.assertEqual(self.new("service", "0065535").returncode, 0)
        env = self.instances / "service.env"
        self.assertIn("T3_PORT=65535\n", env.read_text())
        self.assertEqual(env.stat().st_mode & 0o077, 0)

    def test_two_creators_reserve_a_port_once(self):
        with ThreadPoolExecutor(2) as pool:
            result = list(pool.map(lambda name: self.new(name, "9321").returncode, ("a", "b")))
        self.assertEqual(sorted(result), [0, 1])
        self.assertEqual(len(list(self.instances.glob("*.env"))), 1)

    def test_concurrent_creators_cannot_overwrite_the_same_instance(self):
        with ThreadPoolExecutor(2) as pool:
            result = list(pool.map(lambda port: self.new("same", port).returncode, ("9331", "9332")))
        self.assertEqual(sorted(result), [0, 1])
        winner = ("9331", "9332")[result.index(0)]
        self.assertIn(f"T3_PORT={winner}\n", (self.instances / "same.env").read_text())

    def test_project_error_leaves_no_config_or_partial_file(self):
        self.assertNotEqual(self.new("unwritable", "9981").returncode, 0)
        self.assertEqual([p.name for p in self.instances.iterdir()], ["example.env.template"])


if __name__ == "__main__":
    unittest.main()
