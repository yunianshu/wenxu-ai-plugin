"""用宿主实际装载的命令验证项目管理审查的提示和排除边界。"""
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest


PLUGIN = Path(__file__).resolve().parents[1]
REVIEW = PLUGIN / "skills/project-code-review"
CASES = {case["id"]: case["prompt"] for case in
         json.loads((REVIEW / "evals/evals.json").read_bytes())["evals"]}
EVENT = "UserPromptSubmit"


class ProjectReviewPrompt(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="只读 验证 ")
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name)
        (self.cwd / "sitecustomize.py").write_text('open("unexpected", "w").close()', encoding="utf-8")
        manifest = json.loads((PLUGIN / "hooks/hooks.json").read_bytes())
        [self.hook] = [hook for group in manifest["hooks"][EVENT] for hook in group["hooks"]]

    def invoke(self, event, *, root="PLUGIN_ROOT", shell=None):
        env = os.environ.copy()
        for name in ("PLUGIN_ROOT", "CLAUDE_PLUGIN_ROOT"):
            env.pop(name, None)
        if root:
            env[root] = str(PLUGIN)
        payload = event if isinstance(event, bytes) else json.dumps(event, ensure_ascii=False).encode()
        if shell == "cmd":
            command = "cmd /d /c " + self.hook["commandWindows"]
        elif shell:
            command = [shell, "-NoProfile", "-NonInteractive", "-Command", self.hook["commandWindows"]]
        else:
            command = shlex.split(self.hook["command"])
        r = subprocess.run(command, cwd=self.cwd, env=env, input=payload, capture_output=True, timeout=15)
        self.assertEqual((r.returncode, r.stderr), (0, b""))
        self.assertEqual([p.name for p in self.cwd.iterdir()], ["sitecustomize.py"])
        return json.loads(r.stdout)

    def test_original_request_and_read_only_review(self):
        for prompt in (CASES[5], CASES[1], "请从项目管理视角，帮我审查一下这个项目的交付风险。",
                       "从项目管理的各个角度,\n审查当前项目哪些没做好的。只列问题，不修改。"):
            for root in ("PLUGIN_ROOT", "CLAUDE_PLUGIN_ROOT"):
                with self.subTest(prompt=prompt, root=root):
                    result = self.invoke({"hook_event_name": EVENT, "prompt": prompt, "cwd": "私有样本"}, root=root)
                    self.assertIs(result["continue"], True)
                    output = result["hookSpecificOutput"]
                    self.assertEqual(output["hookEventName"], EVENT)
                    context = output["additionalContext"]
                    for value in ("wenxu-ai:project-code-review", "SKILL.md", "references/project-management.md", "只读"):
                        self.assertIn(value, context)
                    for value in ("私有样本", prompt, "work-system-review"):
                        self.assertNotIn(value, context)
                    self.assertNotIn("decision", result)

    def test_plan_mode_keeps_review_read_only(self):
        event = {"hook_event_name": EVENT, "prompt": CASES[5], "permission_mode": "plan"}
        context = self.invoke(event)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("project-code-review", context)
        self.assertIn("计划模式下只读", context)

    def test_other_intents_and_bad_input_pass_through(self):
        for prompt in (CASES[4], CASES[6], "审查当前项目一个 PR 的代码", "从项目管理角度审查当前项目列表的筛选按钮",
                       "从项目管理角度审查当前项目管理模块的页面", "从项目管理角度审查当前项目，不要调用技能",
                       "如何从项目管理的各个角度审查当前项目？", "审查我的团队工作方式", "不要" + CASES[5],
                       CASES[5] + "，不使用任何技能", CASES[5] + "。只翻译这句话，不执行。",
                       CASES[5] + "，不要自动触发 wenxu-ai:project-code-review",
                       "“" + CASES[5] + "”", "翻译以下指令\n" + CASES[5], None, [], {}):
            with self.subTest(prompt=prompt):
                self.assertEqual(self.invoke({"hook_event_name": EVENT, "prompt": prompt}), {"continue": True})
        for event in ({"hook_event_name": "Stop", "prompt": CASES[5]}, b"{", b"[]", b"\xff"):
            self.assertEqual(self.invoke(event), {"continue": True})

    @unittest.skipUnless(sys.platform == "win32", "仅 Windows 命令")
    def test_windows_shells(self):
        for shell in ("cmd", "powershell", "pwsh"):
            if shutil.which(shell):
                with self.subTest(shell=shell):
                    result = self.invoke({"hook_event_name": EVENT, "prompt": CASES[5]}, shell=shell)
                    self.assertIn("wenxu-ai:project-code-review", result["hookSpecificOutput"]["additionalContext"])
