"""无人值守调度回归。合成客户端只接触本次测试目录，不依赖真实账号。"""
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
    from ready_batch import recommend
    from scheduler import Scheduler, Stop
    from staging import Area, file_key
finally:
    sys.path.pop(0)


CLIENT = r'''
from pathlib import Path
import json, os, sys
assert os.environ["AGENT_CAST_ACTIVE"] == "1"
runtime = Path(os.environ["TMPDIR"])
assert runtime == Path(os.environ["TEMP"]) == Path(os.environ["TMP"])
assert runtime.parent == Path.cwd().parent and runtime.name == "tmp-" + Path.cwd().name
(runtime / "client.tmp").write_bytes(b"runtime")
prompt = sys.stdin.read()
assert "中文调度" in prompt
mode = sys.argv[sys.argv.index("--sandbox")+1]
print("sandbox: " + mode, file=sys.stderr)
for arg in sys.argv:
    if arg.startswith("model_reasoning_effort="):
        print("reasoning effort: " + json.loads(arg.split("=", 1)[1]), file=sys.stderr)
print("session id: local-example", file=sys.stderr)
if mode == "workspace-write":
    assert not Path("verify.py").exists()
    Path("out.txt").write_text("fixed" if "缺少边界" in prompt else "initial", encoding="utf-8")
    answer = "已经完成"
else:
    assert mode == "read-only" and "verdict" in prompt and Path("verify.py").exists()
    good = Path("out.txt").read_text(encoding="utf-8") == "fixed"
    answer = json.dumps({"verdict":"pass" if good else "repair",
                         "findings":[] if good else [{"path":"out.txt","problem":"缺少边界"}]})
Path(sys.argv[sys.argv.index("-o")+1]).write_text(answer, encoding="utf-8")
'''


def task(name="t", deps=(), reads=(), output="out.txt"):
    return dict(id=name, depends_on=list(deps), read_paths=list(reads), write_paths=[output],
                exclusive_resources=[], status="pending", prompt="中文调度 " + name)


PASS = '{"verdict":"pass","findings":[]}'


class Automatic(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="multi-auto-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.seed = self.base / "seed"
        self.seed.mkdir()
        self.out = self.base / "result"
        self.check = self.seed / "verify.py"
        self.check.write_text('print("OK")\n', encoding="utf-8")
        self.plan = dict(inputs=["verify.py"], workers=["writer"], reviewers=["reader"], tasks=[task()],
                         max_calls=8, timeout_seconds=30, checks=[
                             dict(task="t", argv=[sys.executable, "-B", "verify.py"], expect="OK", hint="修复首轮")])
        self.env = patch.object(os, "environ", {**os.environ, "AGENT_CAST_CONFIG": str(self.base / "config.json"),
                                           "HOME": str(self.base), "USERPROFILE": str(self.base),
                                           "TEMP": str(self.base), "TMP": str(self.base)})
        self.env.start()
        self.addCleanup(self.env.stop)
        os.environ.pop("AGENT_CAST_ACTIVE", None)

    def start(self, invoke):
        recommend(self.plan, 2)
        scheduler = Scheduler(self.plan, 2, self.seed, self.out)
        with contextlib.redirect_stderr(io.StringIO()), patch.object(Scheduler, "invoke", invoke):
            result = scheduler.run()
        state = json.loads((self.out / "state.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], state["status"])
        if result["status"] == "blocked":
            self.assertFalse((self.out / "candidate").exists())
            self.assertEqual((self.out / "scratch").is_dir(), bool(result["cleanup"]["retained"]))
        return state

    def cli(self, *args):
        plan = self.base / "plan.json"
        plan.write_text(json.dumps(self.plan), encoding="utf-8")
        return subprocess.run([sys.executable, "-X", "utf8", "-B", str(SCRIPTS / "ready_batch.py"),
                               str(plan), "--root", str(self.seed), *args],
                              text=True, encoding="utf-8", capture_output=True, timeout=60, env=os.environ)

    def test_cli_real_cast_protocol_and_cleanup(self):
        fake = self.base / "模拟 CLI.py"
        fake.write_text(CLIENT, encoding="utf-8")
        self.plan["workers"] = ["missing", "writer"]
        self.plan["reviewers"] = ["writer", "reader"]
        members = {m: dict(kind="codex", cmd=[sys.executable, "-I", "-X", "utf8", str(fake), m],
                           short=m, label=m) for m in ["writer", "reader"]}
        members["missing"] = dict(kind="codex", cmd=[str(self.base / "absent.exe")], short="M", label="M")
        (self.base / "config.json").write_text(json.dumps(dict(members=members, scenes={}, tested={})), encoding="utf-8")
        preview = self.cli("--preview")
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertTrue(json.loads(preview.stdout)["advisory_only"])
        self.assertEqual(preview.stderr, "")
        self.assertFalse((self.base / ".local").exists())
        run = self.cli()
        self.assertEqual(run.returncode, 0, run.stderr)
        result = json.loads(run.stdout)
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["calls"], 5)
        self.out = Path(result["result_dir"])
        self.assertEqual(self.out.parent, self.base / ".local/share/multi-ai/runs")
        self.assertEqual(Path(result["candidate"]), self.out / "candidate")
        cleanup = result["cleanup"]
        self.assertEqual(cleanup["removed"], 7)
        self.assertEqual(cleanup["runtime"]["removed"], 7)
        self.assertGreaterEqual(cleanup["runtime"]["files"], 4)
        state = (self.out / "state.json").read_text(encoding="utf-8")
        self.assertNotIn("中文调度", state)
        self.assertNotIn("local-example", state)
        events = json.loads(state)["events"]
        self.assertEqual([e["member"] for e in events if e["event"] == "dispatch"],
                         ["missing", "writer", "reader", "writer", "reader"])
        self.assertEqual([e["verdict"] for e in events if e["event"] == "review"], ["repair", "pass"])
        self.assertEqual((self.out / "candidate/out.txt").read_text(encoding="utf-8"), "fixed")
        self.assertFalse((self.seed / "out.txt").exists())
        self.assertFalse((self.out / "scratch").exists())
        self.assertFalse(list(self.base.glob("cast-*")))
        self.assertFalse((self.base / "client.tmp").exists())
        self.assertEqual(self.cli("--run", str(self.out)).returncode, 2)
        self.assertEqual((self.out / "state.json").read_text(encoding="utf-8"), state)

    def test_preview_and_output_cannot_be_combined(self):
        invalid = self.cli("--preview", "--run", str(self.out))
        self.assertEqual(invalid.returncode, 2)
        self.assertEqual(invalid.stdout, "")
        self.assertFalse(self.out.exists())
        self.assertFalse((self.base / ".local").exists())

    def test_incomplete_plan_does_not_fall_back_to_preview(self):
        self.plan.pop("checks")
        invalid = self.cli()
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("验收", invalid.stderr)
        self.assertEqual(invalid.stdout, "")
        self.assertFalse((self.base / ".local").exists())
        self.assertTrue(json.loads(self.cli("--preview").stdout)["advisory_only"])

    def test_default_output_inside_inputs_is_rejected_before_writing(self):
        with self.assertRaisesRegex(ValueError, "--run"):
            Area(self.base, None)
        self.assertFalse((self.base / ".local").exists())

    def test_default_stdin_blocked_runs_have_separate_discoverable_results(self):
        (self.base / "config.json").write_text('{"members":{},"scenes":{},"tested":{}}', encoding="utf-8")
        seen = set()
        for _ in range(2):
            proc = subprocess.run([sys.executable, "-X", "utf8", "-B", str(SCRIPTS / "ready_batch.py"), "-"],
                                  cwd=self.seed, input=json.dumps(self.plan), encoding="utf-8",
                                  capture_output=True, timeout=30, env=os.environ)
            self.assertEqual(proc.returncode, 1, proc.stderr)
            state = json.loads(proc.stdout)
            self.assertEqual(state["status"], "blocked")
            result = Path(state["result_dir"])
            self.assertNotIn(result, seen)
            seen.add(result)
            self.assertEqual(result.parent, self.base / ".local/share/multi-ai/runs")
            self.assertEqual(list(result.iterdir()), [result / "state.json"])
            self.assertEqual(json.loads((result / "state.json").read_bytes())["result_dir"], str(result))
            self.assertEqual(state["cleanup"]["retained"], [])
        self.assertTrue(all((p / "state.json").exists() for p in seen))
        self.assertEqual(list(self.seed.iterdir()), [self.check])

    def test_repair_rechecks_revision_and_only_invalidates_downstream(self):
        self.check.write_text('from pathlib import Path\nif Path("out.txt").read_bytes() != b"bad": print("OK")',
                              encoding="utf-8")
        self.plan["tasks"].extend([task("other", output="o.txt"), task("child", ["t"], ["out.txt"], "c.txt")])
        self.plan["max_calls"] = 12
        values = iter([b"bad", b"better", b"good"])
        seen = []
        def invoke(s, member, scene, tid, view, prompt):
            s.record("dispatch", task=tid, member=member)
            seen.append(tid)
            if scene == "review":
                if (view.folder / "out.txt").read_bytes() == b"better":
                    return '{"verdict":"repair","findings":[{"path":"out.txt","problem":"补上遗漏"}]}'
                return PASS
            if tid == "t":
                value = next(values)
                if value == b"good":
                    self.assertIn("修复首轮", prompt)
                    self.assertIn("补上遗漏", prompt)
            elif tid == "child":
                value = (view.folder / "out.txt").read_bytes()
            else:
                value = b"stable"
            (view.folder / s.tasks[tid]["write_paths"][0]).write_bytes(value)
            return "done"
        state = self.start(invoke)
        self.assertEqual(state["status"], "verified")
        self.assertEqual(seen.count("other"), 1)
        self.assertEqual(seen.count("child"), 3)
        self.assertEqual(seen.count("review"), 2)
        self.assertEqual((self.out / "candidate/c.txt").read_bytes(), b"good")
        checks = [e for e in state["events"] if e["event"] == "check"]
        self.assertEqual([e["passed"] for e in checks], [False, True, True])
        self.assertEqual(checks[-1]["digest"], state["digest"])
        self.assertEqual(state["cleanup"]["retained"], [])

    def test_unauthorized_files_are_kept_but_never_integrated(self):
        self.plan["workers"] = ["bad", "writer"]
        self.plan["inputs"].append("base.txt")
        self.plan["tasks"][0]["read_paths"] = ["base.txt"]
        (self.seed / "base.txt").write_bytes(b"original")
        def invoke(s, member, scene, tid, view, prompt):
            if scene == "review":
                self.assertNotIn("manual", prompt)
                return PASS
            (view.folder / "out.txt").write_bytes(b"new")
            if member == "bad":
                (view.folder / "manual").write_bytes(b"unknown")
                (view.folder / "base.txt").write_bytes(b"changed")
            return "done"
        state = self.start(invoke)
        self.assertEqual(state["status"], "verified")
        retained, = state["cleanup"]["retained"]
        self.assertEqual((self.out / "scratch" / retained / "manual").read_bytes(), b"unknown")
        self.assertEqual((self.out / "candidate/base.txt").read_bytes(), b"original")
        self.assertFalse((self.out / "candidate/manual").exists())

    def test_uncertain_keeps_partial_changes_and_does_not_retry(self):
        self.plan["workers"] = ["one", "two"]
        seen = []
        def invoke(s, member, scene, tid, view, prompt):
            seen.append(member)
            (view.folder / "out.txt").write_bytes(b"partial")
            s.stopped.set()
            raise Stop("会话超时")
        state = self.start(invoke)
        self.assertEqual(seen, ["one"])
        self.assertEqual(state["tasks"]["t"], "uncertain")
        self.assertEqual(next((self.out / "scratch").glob("*/out.txt")).read_bytes(), b"partial")

    def test_review_protocol_requires_independent_valid_verdict(self):
        self.plan["reviewers"] = ["writer", "bad", "unknown", "blocked", "duplicate"]
        replies = {"writer": PASS, "bad": '通过', "unknown":
                   '{"verdict":"repair","findings":[{"path":"other","problem":"p"}]}',
                   "blocked": '{"verdict":"blocked","findings":[]}',
                   "duplicate": '{"verdict":"repair","verdict":"pass","findings":[]}'}
        def invoke(s, member, scene, tid, view, prompt):
            if scene == "work":
                (view.folder / "out.txt").write_bytes(b"written")
                return "done"
            self.assertNotEqual(member, "writer")
            self.assertIn("written", prompt)
            return replies[member]
        state = self.start(invoke)
        self.assertEqual(state["status"], "blocked")
        self.assertEqual(sum(e["event"] == "review_rejected" for e in state["events"]), 3)
        self.assertEqual([e["verdict"] for e in state["events"] if e["event"] == "review"], ["blocked"])

    def test_mutated_review_is_not_accepted(self):
        def invoke(s, member, scene, tid, view, prompt):
            (view.folder / "out.txt").write_bytes(member.encode())
            return PASS
        self.assertEqual(self.start(invoke)["status"], "blocked")

    def test_reserves_a_reviewer_and_keeps_failed_partial_write(self):
        self.plan["workers"] = ["reader", "failed", "writer"]
        calls = []
        def invoke(s, member, scene, tid, view, prompt):
            calls.append(member)
            if scene == "review":
                return PASS
            (view.folder / "out.txt").write_bytes(member.encode())
            return None if member == "failed" else "done"
        state = self.start(invoke)
        self.assertEqual(calls, ["failed", "writer", "reader"])
        kept, = state["cleanup"]["retained"]
        self.assertEqual((self.out / "scratch" / kept / "out.txt").read_bytes(), b"failed")
        self.assertEqual((self.out / "candidate/out.txt").read_bytes(), b"writer")

    def test_cyclic_fixes_stop_before_reusing_rejected_revision(self):
        self.check.write_text('print("WRONG")', encoding="utf-8")
        values = iter([b"one", b"two", b"one"])
        def invoke(s, member, scene, tid, view, prompt):
            self.assertEqual(scene, "work")
            (view.folder / "out.txt").write_bytes(next(values))
            return "done"
        state = self.start(invoke)
        self.assertIn("重复失败", state["reason"])
        self.assertEqual(sum(e["event"] == "check" for e in state["events"]), 2)

    def test_external_state_changes_are_never_overwritten(self):
        area = Area(self.seed, self.out)
        area.save({"status":"running"})
        (self.out / "state.json").write_bytes(b"external")
        with self.assertRaises(ValueError):
            area.save({"status":"verified"})
        self.assertEqual((self.out / "state.json").read_bytes(), b"external")

    def test_budget_reserves_calls_even_in_parallel(self):
        self.plan["tasks"].append(task("other", output="another.txt"))
        self.plan["max_calls"] = 1
        def invoke(s, member, scene, tid, view, prompt):
            s.record("dispatch", task=tid)
            (view.folder / s.tasks[tid]["write_paths"][0]).write_bytes(b"done")
            return "done"
        state = self.start(invoke)
        self.assertEqual(state["calls"], 1)
        self.assertEqual(state["status"], "blocked")
        self.assertNotIn("running", state["tasks"].values())

    def test_failed_check_nonzero_or_missing_marker_is_never_success(self):
        self.check.write_text('print("OK")\nraise SystemExit(1)', encoding="utf-8")
        self.plan["checks"].append(dict(self.plan["checks"][0], argv=[sys.executable, "-c", "print('NOTOK')"]))
        def invoke(s, member, scene, tid, view, prompt):
            self.assertEqual(scene, "work")
            (view.folder / "out.txt").write_bytes(b"same")
            return "done"
        state = self.start(invoke)
        self.assertEqual(state["status"], "blocked")
        self.assertEqual([e["passed"] for e in state["events"] if e["event"] == "check"], [False, False])
        self.assertEqual([e["reason"] for e in state["events"] if e["event"] == "rejected"], ["unchanged"])

    def test_unsafe_plan_rejected_before_execution(self):
        for name in ("../outside", ".git/HEAD", ".env.local", "dir/key.pem", "NUL", "a//b", "a:stream"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                file_key(name)
        for changes in ({"checks":[]}, {"reviewers":[]}, {"max_calls":True}, {"reviewers":["writer"]},
                        {"tasks":[task(), task("duplicate")]},
                        {"tasks":[task(), task("consumer", reads=["out.txt"], output="two.txt")]},
                        {"tasks":[task(output="verify.py")]}, {"inputs":["A", "a"]},
                        {"tasks":[task(output="VERIFY.py")], "inputs":[]}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                Scheduler({**self.plan, **changes}, 1, self.seed, self.out)
        self.assertFalse(self.out.exists())
        with self.assertRaises(ValueError):
            Area(self.seed, self.seed / "child")

    def test_blocked_run_removes_consumed_temps_but_not_unpublished_work(self):
        self.check.write_text('from pathlib import Path\nimport tempfile\n'
                              'Path(tempfile.gettempdir(), "job.tmp").write_bytes(b"check")\nprint("OK")',
                              encoding="utf-8")
        def invoke(s, member, scene, tid, view, prompt):
            folder = Path(view.environment()["TMPDIR"])
            (folder / "agent.tmp").write_bytes(b"test")
            if scene == "work":
                (view.folder / "out.txt").write_bytes(b"unique")
                return "done"
            return '{"verdict":"blocked","findings":[]}'
        state = self.start(invoke)
        self.assertEqual(state["status"], "blocked")
        cleanup = state["cleanup"]
        self.assertEqual(cleanup["removed"], 2)
        self.assertEqual(cleanup["runtime"], {"removed":3, "files":3, "bytes":13})
        name, = cleanup["retained"]
        self.assertIn("未交付", cleanup["reasons"][name])
        self.assertEqual((self.out / "scratch" / name / "out.txt").read_bytes(), b"unique")
        self.assertEqual(list((self.out / "scratch").iterdir()), [self.out / "scratch" / name])

    def test_blocked_before_any_write_leaves_only_state(self):
        def invoke(s, member, scene, tid, view, prompt):
            Path(view.environment()["TEMP"], "work.tmp").write_bytes(b"test")
            return None
        state = self.start(invoke)
        self.assertEqual(state["status"], "blocked")
        self.assertEqual(state["cleanup"]["retained"], [])
        self.assertEqual(list(self.out.iterdir()), [self.out / "state.json"])

    def test_missing_verifier_reclaims_unused_copy_and_keeps_only_implementation(self):
        self.plan["checks"][0]["argv"] = [str(self.base / "unavailable-check.exe")]
        def invoke(s, member, scene, tid, view, prompt):
            (view.folder / "out.txt").write_bytes(b"unpublished")
            return "done"
        state = self.start(invoke)
        self.assertEqual(state["status"], "blocked")
        self.assertEqual(state["events"][-2]["event"], "check_unavailable")
        self.assertEqual(state["cleanup"]["removed"], 1)
        self.assertEqual(state["cleanup"]["runtime"]["removed"], 1)
        name, = state["cleanup"]["retained"]
        self.assertEqual((self.out / "scratch" / name / "out.txt").read_bytes(), b"unpublished")

    def test_piped_cli_does_not_create_plan_or_delete_inherited_temp(self):
        (self.base / "unrelated.tmp").write_bytes(b"manual")
        (self.base / "config.json").write_text('{"members":{},"scenes":{},"tested":{}}', encoding="utf-8")
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", str(SCRIPTS / "ready_batch.py"),
                               "-", "--root", str(self.seed), "--run", str(self.out)],
                              cwd=self.base, input=json.dumps(self.plan), encoding="utf-8", text=True,
                              capture_output=True, timeout=30, env=os.environ)
        self.assertEqual(proc.returncode, 1, proc.stderr)
        state = json.loads(proc.stdout)
        self.assertEqual(Path(state["result_dir"]), self.out)
        self.assertFalse((self.base / ".local").exists())
        self.assertEqual(state["cleanup"]["retained"], [])
        self.assertEqual(state["cleanup"]["runtime"]["removed"], 1)
        self.assertFalse((self.out / "scratch").exists())
        self.assertFalse((self.base / "plan.json").exists())
        self.assertEqual((self.base / "unrelated.tmp").read_bytes(), b"manual")
        self.assertTrue(self.check.exists())

    def test_timeout_keeps_its_runtime_and_partial_output(self):
        def invoke(s, member, scene, tid, view, prompt):
            Path(view.environment()["TMP"], "unknown.tmp").write_bytes(b"still-writing")
            (view.folder / "out.txt").write_bytes(b"partial")
            s.stopped.set()
            raise Stop("超时")
        state = self.start(invoke)
        self.assertEqual(state["tasks"]["t"], "uncertain")
        self.assertEqual(len(state["cleanup"]["retained"]), 2)
        self.assertEqual(next((self.out / "scratch").glob("tmp-*/unknown.tmp")).read_bytes(), b"still-writing")
        self.assertEqual(next((self.out / "scratch").glob("job-*/out.txt")).read_bytes(), b"partial")

    def test_runtime_recognizes_client_files_preserves_unknown_and_replaced(self):
        area = Area(self.seed, self.out)
        view = area.copy({})
        root = Path(view.environment()["TMPDIR"])
        node = root / ".tmpNvrfSA"
        node.mkdir()
        (node / "kernel.js").write_bytes(b"a")
        (node / "manual.md").write_bytes(b"keep")
        nested = root / "node-compile-cache/v24.22.3-x64-964aae3f"
        nested.mkdir(parents=True)
        (nested / "abcd1234").write_bytes(b"b")
        (root / "changed.tmp").write_bytes(b"c")
        (root / "cast-answer.abcdefgh").write_bytes(b"d")
        view.finish()
        (root / "changed.tmp").write_bytes(b"changed")
        (root / "late.tmp").write_bytes(b"later")
        result = area.cleanup()
        self.assertEqual(result["runtime"]["files"], 3)
        self.assertEqual(result["retained"], [root.name])
        self.assertFalse((node / "kernel.js").exists())
        self.assertFalse((root / "node-compile-cache").exists())
        self.assertEqual((node / "manual.md").read_bytes(), b"keep")
        self.assertEqual((root / "changed.tmp").read_bytes(), b"changed")
        self.assertEqual((root / "late.tmp").read_bytes(), b"later")

    def test_runtime_hard_link_never_touches_external_file(self):
        area = Area(self.seed, self.out)
        view = area.copy({})
        root = Path(view.environment()["TMP"])
        outside = self.base / "private"
        outside.write_bytes(b"do-not-delete")
        os.link(outside, root / "link.tmp")
        (root / "safe.tmp").write_bytes(b"disposable")
        view.finish()
        result = area.cleanup()
        self.assertIn(root.name, result["retained"])
        self.assertEqual(outside.read_bytes(), b"do-not-delete")
        self.assertTrue((root / "link.tmp").exists())
        self.assertFalse((root / "safe.tmp").exists())

    def test_bun_cleanup_requires_matching_name_and_header(self):
        area = Area(self.seed, self.out)
        view = area.copy({})
        root = Path(view.environment()["TEMP"])
        binary = b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\0\0"
        disposable = root / ".bun-3859825750-3cba9b8dc4fa4e45.node"
        disguised = root / ".bun-3859825750-b40495bfee7752e2.dll"
        disposable.write_bytes(binary)
        disguised.write_bytes(b"user text")
        (root / "user.dll").write_bytes(binary)
        view.finish()
        result = area.cleanup()
        self.assertEqual(result["runtime"]["files"], 1)
        self.assertFalse(disposable.exists())
        self.assertEqual(disguised.read_bytes(), b"user text")
        self.assertEqual((root / "user.dll").read_bytes(), binary)

    def test_change_during_busy_retry_retains_file(self):
        area = Area(self.seed, self.out)
        view = area.copy({})
        root = Path(view.environment()["TEMP"])
        target = root / "cache.tmp"
        target.write_bytes(b"first")
        view.finish()
        def change(path):
            path.write_bytes(b"second")
            raise PermissionError
        with patch.object(Path, "unlink", change):
            result = area.cleanup()
        self.assertEqual(result["retained"], [root.name])
        self.assertEqual(target.read_bytes(), b"second")

    def test_windows_directory_sharing_conflict_rechecks_until_released(self):
        area = Area(self.seed, self.out)
        view = area.copy({})
        view.finish()
        original = Path.rmdir
        attempts = []
        def held(directory):
            if directory == view.folder:
                attempts.append(directory)
                if len(attempts) <= 5:
                    error = PermissionError("被占用")
                    error.winerror = 32
                    raise error
            return original(directory)
        with patch.object(Path, "rmdir", held), patch("staging.time.sleep") as wait:
            result = area.cleanup()
        self.assertEqual(len(attempts), 6)
        self.assertEqual(wait.call_count, 5)
        self.assertEqual(result["retained"], [])
        self.assertFalse(area.scratch.exists())

    def test_transient_busy_handle_retries_only_unchanged_files(self):
        area = Area(self.seed, self.out)
        view = area.copy({"input.txt":b"copy"})
        target = view.folder / "input.txt"
        view.finish()
        remove = Path.unlink
        attempts = []
        def busy(path):
            attempts.append(path)
            if len(attempts) == 1:
                raise PermissionError
            return remove(path)
        with patch.object(Path, "unlink", busy):
            result = area.cleanup()
        self.assertEqual(attempts, [target, target])
        self.assertEqual(result["retained"], [])
        self.assertFalse(area.scratch.exists())

    def test_atomic_state_replace_failure_does_not_leave_temp(self):
        area = Area(self.seed, self.out)
        area.save({"status":"running"})
        with patch("os.replace", side_effect=PermissionError), self.assertRaises(PermissionError):
            area.save({"status":"verified"})
        self.assertEqual({p.name for p in self.out.iterdir()}, {"scratch","state.json"})
        self.assertEqual(json.loads((self.out / "state.json").read_bytes())["status"],"running")

    def test_cleanup_requires_original_identity_digest_and_inventory(self):
        area = Area(self.seed, self.out)
        copies = [area.copy({"nested/a":b"x"}) for _ in range(4)]
        for view in copies:
            view.finish()
        (copies[0].folder / "nested/a").write_bytes(b"changed")
        (copies[1].folder / "private").write_bytes(b"user")
        keepsake = self.base / "mine"
        keepsake.write_bytes(b"x")
        (copies[2].folder / "nested/a").unlink()
        os.link(keepsake, copies[2].folder / "nested/a")
        outside = area.scratch / "job-foreign"
        outside.mkdir()
        result = area.cleanup()
        self.assertEqual(result["removed"], 1)
        self.assertFalse(copies[3].folder.exists())
        self.assertEqual((copies[0].folder / "nested/a").read_bytes(), b"changed")
        self.assertEqual((copies[1].folder / "private").read_bytes(), b"user")
        self.assertEqual(keepsake.read_bytes(), b"x")
        self.assertTrue((copies[2].folder / "nested/a").exists())
        self.assertTrue(outside.exists())


if __name__ == "__main__":
    unittest.main()
