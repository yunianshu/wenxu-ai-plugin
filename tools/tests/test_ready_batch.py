"""在内存和临时目录验证多助手批次推荐，不派发真实任务。"""

import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[2] / "wenxu-ai" / "skills" / "multi-ai"
SCRIPT = SKILL / "scripts" / "ready_batch.py"
recommend = runpy.run_path(str(SCRIPT))["recommend"]


def task(name, status="pending", *, deps=(), read=(), write=(), resources=()):
    return {"id": name, "status": status, "depends_on": list(deps), "read_paths": list(read),
            "write_paths": list(write), "exclusive_resources": list(resources)}


class ReadyBatchTests(unittest.TestCase):
    def test_documented_plan_and_integration_order(self):
        example = (SKILL / "references/execution.md").read_text(encoding="utf-8")
        plan = json.loads(example.split("```json", 1)[1].split("```", 1)[0])
        first = recommend(plan, 3)
        self.assertTrue(first["advisory_only"])
        self.assertEqual(first["recommended_batch"], ["backend", "frontend"])
        self.assertEqual(first["waiting"], {"e2e": {"depends_on": ["backend", "frontend"]}})
        plan["tasks"][1]["status"] = "integrated"
        plan["tasks"][2]["status"] = "ready_to_merge"
        self.assertEqual(recommend(plan, 3)["waiting"]["e2e"], {"depends_on": ["frontend"]})
        plan["tasks"][2]["status"] = "integrated"
        self.assertEqual(recommend(plan, 3)["recommended_batch"], ["e2e"])

    def test_shared_reads_and_conflicting_writes(self):
        plan = {"tasks": [
            task("甲", read=["api/schema"], write=["Web/"], resources=["DB:one"]),
            task("乙", read=["api/schema"], write=["web2/"]),
            task("丙", read=[r"WEB\index.html"]),
            task("丁", write=["Api/"]),
            task("戊", resources=["db:ONE"]),
            task("己", write=["."]),
        ]}
        result = recommend(plan, 6)
        self.assertEqual(result["recommended_batch"], ["甲", "乙"])
        for name in ("丙", "戊"):
            self.assertEqual(result["waiting"][name], {"conflicts_with": ["甲"]})
        for name in ("丁", "己"):
            self.assertEqual(result["waiting"][name], {"conflicts_with": ["甲", "乙"]})

    def test_ownership_capacity_and_blocked_dependencies(self):
        for state in ("running", "reviewing", "ready_to_merge", "uncertain"):
            with self.subTest(state=state):
                plan = {"tasks": [
                    task("owner", state, write=["src"]),
                    task("other", read=["src/ui"]),
                    task("blocked", "blocked"), task("failed", "failed"),
                    task("downstream", deps=["blocked", "failed"]),
                    task("first"), task("second"),
                ]}
                result = recommend(plan, 2)
                self.assertEqual(result["active"], ["owner"])
                self.assertEqual(result["recommended_batch"], ["first"])
                self.assertEqual(result["waiting"]["other"], {"conflicts_with": ["owner"]})
                self.assertEqual(result["waiting"]["downstream"], {"depends_on": ["blocked", "failed"]})
                self.assertEqual(result["waiting"]["second"], {"capacity": 2})
                self.assertEqual("owner" in result["blocked_or_failed"], state == "uncertain")

    def test_inconsistent_ownership_and_invalid_dependencies(self):
        for tasks in (
            [task("x", "uncertain", write=["ui"]), task("y", "running", read=["ui/page"])],
            [task("x", "running", resources=["db"]), task("y", "reviewing", resources=["DB"])],
            [task("x"), task("y", "running", deps=["x"])],
            [task("x", "failed"), task("y", "integrated", deps=["x"])],
            [task("x", "integrated", deps=["y"]), task("y", "integrated", deps=["x"])],
            [task("x", deps=["missing"])], [task("x"), task("x")],
            [task("x", "verified")], [{"id": "x", "status": "pending"}],
        ):
            with self.subTest(tasks=tasks), self.assertRaises(ValueError):
                recommend({"tasks": tasks}, 3)

    def test_unsafe_paths_and_invalid_capacity(self):
        for path in ("/root", "C:/x", r"\\server\file", "a/../b", "./a", "a//b", "src/*.py", "dir./x"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                recommend({"tasks": [task("x", write=[path])]}, 1)
        for limit in (True, 0, -1, 1.5):
            with self.subTest(limit=limit), self.assertRaises(ValueError):
                recommend({"tasks": []}, limit)

    def test_explicit_preview_is_read_only_and_rejects_duplicate_fields(self):
        plan = {"tasks": [task("前端", "running", write=["web"]), task("审查", read=["web"])]}
        valid = json.dumps(plan, ensure_ascii=False)
        duplicate = valid.replace('"write_paths": ["web"]', '"write_paths": ["web"], "write_paths": []')
        with tempfile.TemporaryDirectory(prefix="调度 计划 ") as folder:
            path = Path(folder) / "计划.json"
            for text, code in ((valid, 0), (duplicate, 2)):
                with self.subTest(code=code):
                    data = text.encode("utf-8-sig")
                    path.write_bytes(data)
                    result = subprocess.run([sys.executable, "-X", "utf8", "-B", str(SCRIPT), str(path), "--preview"],
                                            cwd=folder, capture_output=True, encoding="utf-8", timeout=15)
                    self.assertEqual(result.returncode, code, result.stderr)
                    if code:
                        self.assertEqual(result.stdout, "")
                        self.assertIn("write_paths", result.stderr)
                    else:
                        self.assertEqual(json.loads(result.stdout), recommend(plan, 3))
                    self.assertEqual(path.read_bytes(), data)
                    self.assertEqual(list(path.parent.iterdir()), [path])
