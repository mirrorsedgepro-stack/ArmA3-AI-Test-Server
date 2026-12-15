"""Offline integration checks. Run with python3 -m unittest discover -s test."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import bed


class TestBed(unittest.TestCase):
    def setUp(self):
        stack = self.enterContext(contextlib.ExitStack())
        root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.root = root
        self.calls = []
        self.output = stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        stack.enter_context(patch.multiple(
            bed, ROOT=str(root), STATE=str(root / "bed.json"), M=str(root / "merged"),
            Q=str(root / "merged/chrtest/q"), FILES=10, LIVE="example", LOCK=root / "shared" / "live.lock",
            sh=self.shell, sudo=self.sudo, pack=lambda *args: None, logs=lambda *args: ["CHRT|boot|"]))
        stack.enter_context(patch.object(bed.subprocess, "Popen")).return_value.pid = os.getpid()

    def shell(self, *args):
        self.calls.append(args)
        return subprocess.CompletedProcess(args, 0, "", "")

    def sudo(self, *args, **kw):
        if args[0] == "install":
            if "-d" in args: Path(args[-1]).mkdir(parents=True)
            else: Path(args[-1]).write_text(kw["input"])
        if args[0] == "cat": return Path(args[-1]).read_text()

    def test_start(self):
        bed.up("antistasi", "none", hc=1)
        st = bed.state()
        self.assertEqual(len(st["steps"]), 10)
        self.assertNotIn("password", self.output.getvalue() + json.dumps(st))
        runs = [a for a in self.calls if a[:2] == ("docker", "run")]
        self.assertEqual(len(runs), 2)
        self.assertTrue(any(a.startswith("-password=") and len(a)>10 for a in runs[1]))
        bed.down()
        self.assertIsNone(bed.state())

    def test_busy_mount(self):
        bed.write_state({"run": "test"})
        failure = subprocess.CompletedProcess([], 1, "", "target busy")
        with patch.object(bed, "containers", return_value={}), patch.object(bed, "mounts", return_value={bed.M}), \
                patch.object(bed, "sh", return_value=failure):
            with self.assertRaisesRegex(SystemExit, "target busy"): bed.down()
        self.assertIsNotNone(bed.state())
        bed.down()
        self.assertIsNone(bed.state())

    def test_running_doctor(self):
        with patch.object(bed, "running", return_value=True): bed.down("doctor")
        self.assertFalse(self.calls)

    def test_cli_verdict(self):
        bed.write_state({"run": str(self.root)})
        rows = [("verdict", '["a",true,"ok"]'), ("verdict", '["b",false,"failed"]')]
        def run(code, timeout, label):
            self.assertEqual((code, timeout, label), ("true", 11, "demo"))
            lines = [f"CHRT@x|{i}|0|1|{tag}|{data}" for i, (tag, data) in enumerate(rows)]
            return bed.record(dict(run=str(self.root), profile="map"), label, "file", "x",
                              bed.time.time(), lines + ["CHRT|done|true"], 0, 2, "ok")
        with patch.object(bed, "run", run), patch.object(bed.sys, "stdin", io.StringIO("true")):
            with self.assertRaises(SystemExit) as result: bed.cli_run(["-", "11", "--label", "demo"])
        self.assertEqual(result.exception.code, 3)
        self.assertEqual(bed.totals(self.root)["failed"], 1)
        self.assertEqual(bed.totals(self.root)["passed"], 1)

    def test_missing_draw(self):
        bed.write_state({"run": str(self.root)})
        with patch.dict("sys.modules", draw=None), patch.object(bed, "scen") as scen:
            scen.return_value = ([("drive", ["arrived", 1, 2, 0, [], "server"]), ("trace", [])], [])
            self.assertTrue(bed.s_drive(["1","2","3","4"]))
            scen.return_value = ([("route", [[1,2],[3,4],"SAFE",1,0,0,[]])], [])
            self.assertFalse(bed.s_routes(["1","2","3","4"]))

    def test_rejected_live_start(self):
        bed.acquire(bed.LOCK, lambda _: False, "8", "chrtest8")
        slot = self.root / "unused"
        top = subprocess.CompletedProcess([], 0, 'arma3server_x64 -mod="mods/example"', "")
        with patch.object(bed, "ROOT", str(slot)), patch.object(bed, "sh", return_value=top), \
                patch.object(bed, "running", return_value=True):
            with self.assertRaisesRegex(SystemExit, "slot 8"): bed.up("live")
        self.assertFalse(slot.exists())

    def test_failed_live_start(self):
        top = subprocess.CompletedProcess([], 0, 'arma3server_x64 -mod="mods/example"', "")
        with patch.object(bed, "sh", return_value=top), patch.object(bed, "running", return_value=False), \
                patch.object(bed, "start", side_effect=SystemExit("failed")):
            with self.assertRaisesRegex(SystemExit, "failed"): bed.up("live")
        self.assertFalse(bed.LOCK.exists())

    def test_timeout_and_server_loss(self):
        bed.up("map", "none")
        for active, outcome in [(True, "timeout"), (False, "server stopped")]:
            lines = [bed.datetime.datetime.now(bed.datetime.timezone.utc).isoformat() + " CHRT|boot|"]
            with patch.object(bed, "running", side_effect=[True, active]), \
                    patch.object(bed, "logs", return_value=lines), patch.object(bed.time, "sleep"):
                with self.assertRaises(SystemExit): bed.run("true", -1)
            rec = list(bed.records(bed.state()["run"], "commands.jsonl"))[-1]
            self.assertEqual(rec["outcome"], outcome)
            self.assertFalse(rec["started"])
            self.assertFalse(list(self.root.glob("busy.*")))

    def test_campaign_support(self):
        bed.write_state(dict(profile="live", run=str(self.root), hc=0, modified=True))
        for added, bad, expected in [([], [], True), (["New"], [], True), (["New"], ["Old"], False)]:
            result = [1+len(added), 1, bad, 5, [], 10, 10, 0, 30, 5, 1]
            checks = [("campaign", result), ("campaign_towns", added)]
            with patch.object(bed, "scen", side_effect=[([("start", "loading")], []), (checks, [])]), \
                    patch.object(bed, "all_errors", return_value=({}, [])):
                self.assertEqual(bed.s_campaign(), expected)
        self.assertIn("New", self.output.getvalue())
        self.assertFalse((self.root / "baseline-live.json").exists())

    def test_stale_clients(self):
        with patch.object(bed, "containers", side_effect=[{}, {bed.NAME + "-hc1": "running"}, {}]):
            bed.up("map", "none")
        self.assertIn(("docker", "rm", "-f", bed.NAME + "-hc1"), self.calls)
        self.assertIn("cleaning stale", self.output.getvalue())
