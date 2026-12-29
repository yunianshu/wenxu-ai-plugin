"""跨轮回收用临时用户目录和模拟调用，验证授权范围及历史记录的完整性。"""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[2] / "wenxu-ai" / "skills" / "multi-ai" / "scripts"
sys.path.insert(0, str(SCRIPTS))
try:
    import history_cleanup as history
    import staging
    from scheduler import Scheduler, Stop
finally:
    sys.path.pop(0)


class HistoryCleanup(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="multi-history-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.source = self.base / "source"
        self.source.mkdir()
        self.registry = self.base / ".config" / "multi-ai" / "cleanup"
        env = patch.object(os, "environ", {**os.environ, "HOME": str(self.base), "USERPROFILE": str(self.base)})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("AGENT_CAST_ACTIVE", None)

    def execute(self, name, hold=(), condition="ok", source=None):
        plan = dict(inputs=[], workers=["writer"], reviewers=["reader"], max_calls=4, timeout_seconds=20,
                    tasks=[dict(id="t", depends_on=[], read_paths=[], write_paths=["out.txt"],
                                exclusive_resources=[], status="pending", prompt="仅用于测试的任务正文")],
                    checks=[dict(task="t", argv=[sys.executable, "-B", "-c", "print('OK')"],
                                 hint="检查输出", expect="OK")])
        root = self.base / name
        def invoke(scheduler, member, scene, tid, view, prompt):
            if scene == "review":
                if condition == "blocked":
                    return '{"verdict":"blocked","findings":[]}'
                return '{"verdict":"pass","findings":[]}'
            if condition == "missing":
                return None
            (view.folder / "out.txt").write_bytes(b"implementation")
            temp = Path(view.environment()["TEMP"])
            (temp / "cache").mkdir()
            (temp / "cache" / "archive.tmp").write_bytes(b"disposable")
            if condition == "timeout":
                scheduler.stopped.set()
                raise Stop("回执未知")
            return "done"

        remove = staging.remove_entry
        def busy(path, *args):
            if path.name in hold:
                raise PermissionError("临时占用")
            return remove(path, *args)

        with patch.object(Scheduler, "invoke", invoke), patch.object(staging, "remove_entry", busy), \
                contextlib.redirect_stderr(io.StringIO()):
            result = Scheduler(plan, 1, source or self.source, root).run()
        state = json.loads((root / "state.json").read_bytes())
        self.assertEqual(result["cleanup"], state["cleanup"])
        return state

    def pending(self):
        first = self.execute("one", {"archive.tmp"})
        self.assertEqual(first["status"], "verified")
        target, = (self.base / "one/scratch").rglob("archive.tmp")
        ticket, = self.registry.glob("*/*.json")
        self.assertEqual(first["cleanup"]["history"]["checked"], 0)
        self.assertIn("retry_id", first["cleanup"])
        self.assertNotIn("仅用于测试的任务正文", ticket.read_text(encoding="utf-8"))
        self.assertNotIn("archive.tmp", ticket.read_text(encoding="utf-8"))
        return target, ticket

    def test_released_cache_reclaimed_across_result_parents_once(self):
        target, ticket = self.pending()
        old = (self.base / "one/state.json").read_bytes()
        (self.base / "elsewhere").mkdir()
        state = self.execute("elsewhere/two")
        report = state["cleanup"]["history"]
        self.assertEqual((report["checked"], report["cleared"], report["files"], report["directories"]),
                         (1, 1, 1, 3))
        self.assertEqual(report["bytes"], len(b"disposable"))
        self.assertFalse(target.exists())
        self.assertFalse(ticket.exists())
        self.assertFalse((self.base / "one/scratch").exists())
        self.assertEqual((self.base / "one/state.json").read_bytes(), old)
        self.assertEqual((self.base / "one/candidate/out.txt").read_bytes(), b"implementation")
        self.assertEqual(self.execute("three")["cleanup"]["history"]["checked"], 0)

    def test_preview_preserves_history_until_next_default_run(self):
        target, ticket = self.pending()
        config = self.base / "config.json"
        config.write_text('{"members":{},"scenes":{},"tested":{}}', encoding="utf-8")
        cmd = [sys.executable, "-X", "utf8", "-B", str(SCRIPTS / "ready_batch.py"), "-"]
        plan = dict(inputs=[], workers=["offline"], reviewers=["reader"], max_calls=2, timeout_seconds=20,
                    tasks=[dict(id="job", prompt="测试", status="pending", depends_on=[], read_paths=[],
                                write_paths=["test.txt"], exclusive_resources=[])],
                    checks=[dict(task="job", argv=[sys.executable, "-B", "-c", "print('OK')"],
                                 expect="OK", hint="检查输出")])
        args = dict(cwd=self.source, env={**os.environ, "AGENT_CAST_CONFIG": str(config)},
                    capture_output=True, input=json.dumps(plan), encoding="utf-8", timeout=30)
        preview = subprocess.run([*cmd, "--preview"], **args)
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertTrue(json.loads(preview.stdout)["advisory_only"])
        self.assertTrue(target.exists() and ticket.exists())
        self.assertFalse((self.base / ".local").exists())
        run = subprocess.run(cmd, **args)
        self.assertEqual(run.returncode, 1, run.stderr)
        self.assertEqual(json.loads(run.stdout)["cleanup"]["history"]["cleared"], 1)
        self.assertFalse(target.exists() or ticket.exists())

    def test_other_project_and_fake_sibling_not_scanned(self):
        target, ticket = self.pending()
        other = self.base / "other"
        other.mkdir()
        decoy = self.base / "decoy/scratch/tmp-job-abcdefgh"
        decoy.mkdir(parents=True)
        (decoy / "unknown.tmp").write_bytes(b"user")
        (self.base / "decoy/state.json").write_bytes((self.base / "one/state.json").read_bytes())
        self.assertEqual(self.execute("two", source=other)["cleanup"]["history"]["checked"], 0)
        self.assertTrue(target.exists() and ticket.exists())
        self.assertEqual(self.execute("three")["cleanup"]["history"]["cleared"], 1)
        self.assertEqual((decoy / "unknown.tmp").read_bytes(), b"user")

    def test_occupied_record_retried_when_later_run_is_blocked(self):
        target, ticket = self.pending()
        with ticket.open("r+b") as f:
            history.lock_record(f)
            busy = self.execute("two")["cleanup"]["history"]
        self.assertEqual(len(busy["retained"]), 1)
        self.assertTrue(target.exists())
        state = self.execute("three", condition="missing")
        self.assertEqual(state["status"], "blocked")
        self.assertEqual(state["cleanup"]["history"]["cleared"], 1)
        self.assertFalse(ticket.exists())

    def test_changed_file_kept_but_unrelated_copy_can_be_reclaimed(self):
        self.execute("one", {"archive.tmp", "out.txt"})
        target, = (self.base / "one/scratch").rglob("archive.tmp")
        target.write_bytes(b"manual")
        state = self.execute("two")
        report = state["cleanup"]["history"]
        self.assertEqual(len(report["retained"]), 1)
        self.assertEqual(target.read_bytes(), b"manual")
        self.assertFalse(list((self.base / "one/scratch").glob("job-*/out.txt")))
        self.assertEqual((self.base / "one/candidate/out.txt").read_bytes(), b"implementation")

    def test_replaced_directory_with_matching_bytes_is_not_reclaimed(self):
        target, ticket = self.pending()
        old = target.parent
        moved = old.with_name("previous")
        old.rename(moved)
        old.mkdir()
        target.write_bytes(b"disposable")
        self.assertTrue(self.execute("two")["cleanup"]["history"]["retained"])
        self.assertTrue(target.exists() and ticket.exists())
        self.assertEqual((moved / "archive.tmp").read_bytes(), b"disposable")

    def test_unrecognized_file_protects_entire_group(self):
        target, ticket = self.pending()
        surprise = target.with_name("late.tmp")
        surprise.write_bytes(b"not registered")
        report = self.execute("two")["cleanup"]["history"]
        self.assertTrue(report["retained"])
        self.assertTrue(target.exists() and surprise.exists() and ticket.exists())

    def test_hard_link_never_modifies_other_owner(self):
        target, ticket = self.pending()
        other = self.base / "mine"
        os.link(target, other)
        self.assertTrue(self.execute("two")["cleanup"]["history"]["retained"])
        self.assertTrue(ticket.exists() and target.exists())
        self.assertEqual(other.read_bytes(), b"disposable")

    @unittest.skipUnless(os.name == "nt", "仅 Windows 支持此数据流检查")
    def test_windows_extra_stream_protects_registered_file(self):
        target, ticket = self.pending()
        stream = Path(str(target) + ":manual")
        stream.write_bytes(b"private")
        report = self.execute("two")["cleanup"]["history"]
        self.assertTrue(report["retained"])
        self.assertEqual(report["files"], 0)
        self.assertTrue(ticket.exists() and target.exists())
        self.assertEqual(stream.read_bytes(), b"private")

    def test_unverified_work_and_uncertain_runtime_are_not_enrolled(self):
        for condition in ("blocked", "timeout"):
            first = self.execute(condition, condition=condition)
            self.assertNotIn("retry_id", first["cleanup"])
        report = self.execute("after")["cleanup"]["history"]
        self.assertEqual(report["checked"], 0)
        for name in ("blocked", "timeout"):
            self.assertEqual(len(list((self.base / name / "scratch").rglob("out.txt"))), 1)
        self.assertEqual(len(list((self.base / "timeout/scratch").rglob("archive.tmp"))), 1)

    def test_state_changed_to_running_protects_previous_files(self):
        target, ticket = self.pending()
        path = self.base / "one/state.json"
        state = json.loads(path.read_bytes())
        state["status"] = "running"
        path.write_text(json.dumps(state), encoding="utf-8")
        self.assertTrue(self.execute("two")["cleanup"]["history"]["retained"])
        self.assertTrue(ticket.exists() and target.exists())

    def test_modified_candidate_protects_duplicate(self):
        self.execute("one", {"out.txt"})
        (self.base / "one/candidate/out.txt").write_bytes(b"manual")
        self.assertTrue(self.execute("two")["cleanup"]["history"]["retained"])
        self.assertTrue(list((self.base / "one/scratch").rglob("out.txt")))

    def test_damaged_receipt_does_not_change_new_verdict(self):
        target, ticket = self.pending()
        ticket.write_bytes(b"{}")
        state = self.execute("two")
        self.assertEqual(state["status"], "verified")
        self.assertTrue(state["cleanup"]["history"]["retained"])
        self.assertTrue(target.exists() and ticket.exists())

    def test_registration_error_keeps_residual_and_reports_warning(self):
        with patch.object(history, "publish", side_effect=PermissionError):
            first = self.execute("one", {"archive.tmp"})
        self.assertIn("warning", first["cleanup"]["history"])
        self.assertNotIn("retry_id", first["cleanup"])
        self.assertFalse(self.execute("two")["cleanup"]["history"]["checked"])
        self.assertTrue(list((self.base / "one/scratch").rglob("archive.tmp")))

    def test_only_empty_scratch_can_also_be_reclaimed(self):
        first = self.execute("one", {"scratch"})
        self.assertEqual(first["cleanup"]["retained"], ["scratch"])
        report = self.execute("two")["cleanup"]["history"]
        self.assertEqual((report["files"], report["directories"]), (0, 1))
        self.assertFalse((self.base / "one/scratch").exists())


if __name__ == "__main__":
    unittest.main()
