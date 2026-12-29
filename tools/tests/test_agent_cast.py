"""在临时工作区验证协作边界、Git 差异、模型选择和会话行为。"""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch


ENTRY = Path(__file__).resolve().parents[2] / "wenxu-ai" / "skills" / "agent-cast" / "cast.py"
spec = importlib.util.spec_from_file_location("agent_cast", ENTRY)
cast = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cast)


# 模拟两个本地进程的通信，不加载真实登录信息，也不发送网络请求。
ASSISTANT = r'''
import json, os, sys

assert os.environ["AGENT_CAST_ACTIVE"] == "1"
assert not any(os.getenv(k) for k in ("ZCODE_SESSION_ID", "KIMI_CODE_SESSION_ID", "KIMI_CODE_WORKSPACE_ID"))
if sys.argv[1] == "-p":
    assert "中文测试" in sys.argv[2] and sys.argv[3] == "--cwd"
    assert os.path.samefile(sys.argv[4], os.getcwd()) and sys.argv[5] == "--json"
    print('启动日志 {"event":"ready"}')
    print(json.dumps({"type":"result", "response":"ZCode 正文", "sessionId":"sess_z", "usage":{"total":2}}))
else:
    assert sys.argv[1:] == ["acp"]
    options = [
        {"id":"model", "currentValue":"alpha/full", "options":[{"value":"alpha/small"},{"value":"alpha/full"}]},
        {"id":"thinking", "category":"thought_level", "currentValue":"low", "options":[{"value":"low"},{"value":"high"}]},
    ]
    for line in sys.stdin:
        msg = json.loads(line)
        method, params = msg["method"], msg["params"]
        if os.getenv("CAST_TEST_METHODS"):
            with open(os.environ["CAST_TEST_METHODS"],"a") as out:
                print(method,file=out)
        if method == "initialize":
            result = {"protocolVersion":1, "agentCapabilities":{"loadSession":True, "promptCapabilities":{"image":True}}}
        elif method in ("session/new", "session/load"):
            assert os.path.samefile(params["cwd"], os.getcwd())
            if method == "session/load":
                assert params["sessionId"] == "sess_k"
                result = {"sessionId":"sess_k","models":{"currentModelId":"older/resumed"}}
            else:
                result = {"sessionId":"sess_k","configOptions":options}
        elif method == "session/set_config_option":
            if not os.getenv("CAST_TEST_REJECT"):
                next(o for o in options if o["id"] == params["configId"])["currentValue"]=params["value"]
            result = {"configOptions":options}
        elif method == "session/prompt":
            assert params["sessionId"] == "sess_k" and "中文测试" in params["prompt"][0]["text"]
            for part in ("Kimi ", "正文"):
                update = {"sessionUpdate":"agent_message_chunk", "content":{"type":"text", "text":part}}
                print(json.dumps({"jsonrpc":"2.0", "method":"session/update", "params":{"update":update}}))
            result = {"stopReason":"end_turn"}
        else:
            raise AssertionError(method)
        print(json.dumps({"jsonrpc":"2.0", "id":msg["id"], "result":result}), flush=True)
'''


ZCODE_SERVER = r'''
import json, os, sys

assert sys.argv[1:] == ["app-server", "--stdio"]
assert os.environ["AGENT_CAST_ACTIVE"] == "1"
rows = json.loads(os.environ["CAST_TEST_CATALOG"])
current = rows[0]["ref"]
sid = "sess_z"
previous = {"info":{"messageId":"old","role":"assistant","sessionId":sid,"model":current},
            "parts":[{"type":"text","text":"旧回复"}]}
messages = [previous]
for line in sys.stdin:
    msg = json.loads(line)
    method = msg["method"]
    params = msg["params"]
    with open(os.environ["CAST_TEST_METHODS"],"a") as out:
        print(method,file=out)
    if method in ("session/create","session/resume"):
        assert os.path.samefile(params["workspace"]["workspacePath"], os.getcwd())
        if method == "session/create":
            assert params["persistence"] == "deferred" and params["titleGenerationEnabled"] is False
            assert params["mode"] == ("edit" if os.getenv("CAST_TEST_REJECT") == "permission" else "plan")
        else:
            assert params["sessionId"] == sid
        print(json.dumps({"id":msg["id"],"method":"session/requestRuntimePreferences"}),flush=True)
        assert "result" in json.loads(sys.stdin.readline())
    elif method == "session/setMode":
        assert params == {"sessionId":sid,"mode":"plan"}
    elif method == "session/setModel":
        assert params["sessionId"] == sid and params["persistAsWorkspaceLastUsed"] is False
        if os.getenv("CAST_TEST_REJECT") != "switch":
            current = params["model"]
    elif method == "session/send":
        assert params["sessionId"] == sid and params["modelSelection"] == current
        assert "中文测试" in params["content"]
        assert current["providerId"] == "b" and current["modelId"] == "shared"
        if os.getenv("CAST_TEST_REJECT") == "permission":
            print(json.dumps({"id":99,"method":"interaction/requestPermission"}),flush=True)
            assert "error" in json.loads(sys.stdin.readline())
        print(json.dumps({"method":"state.updated","params":{"sessionId":"other","reason":"prompt_failed"}}))
        print(json.dumps({"method":"state.updated","params":{"sessionId":sid,"reason":"prompt_completed"}}))
    elif method == "session/read":
        assert params["sessionId"] == sid
        actual = rows[0]["ref"] if os.getenv("CAST_TEST_REJECT") == "reply" else current
        if os.getenv("CAST_TEST_REJECT") != "stale":
            messages.append({"info":{"messageId":"new","sessionId":sid,"role":"assistant","model":actual,"finish":"stop"},
                             "parts":[{"type":"reasoning","text":"内部内容"},{"type":"text","text":"本轮回执"}]})
    else:
        raise AssertionError(method)
    result = {"session":{"sessionId":sid},"settings":{"model":{"current":current,"available":rows}},"messages":messages}
    if method == "session/send":
        result = {"sessionId":sid,"accepted":True}
    print(json.dumps({"id":msg["id"],"result":result}),flush=True)
'''


class AgentCastTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="cast 中文 ")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.config = self.home / "config.json"
        tempdir = patch.object(tempfile, "tempdir", str(self.home))
        tempdir.start()
        self.addCleanup(tempdir.stop)
        # 避免 Windows 上整体还原进程环境时丢失值为空的 Git 配置变量。
        env = patch.object(os, "environ", {
            **os.environ,
            "AGENT_CAST_CONFIG": str(self.config), "HOME": str(self.home), "USERPROFILE": str(self.home),
            "AGENT_CAST_TIMEOUT": "0.25", "TMPDIR": str(self.home), "TEMP": str(self.home),
        })
        env.start()
        self.addCleanup(env.stop)
        for key in (*cast.HOST_SESSION_VARS, cast.MARK):
            os.environ.pop(key, None)
        os.environ["ZCODE_DATA_BASE_DIR"] = str(self.home)
        os.environ["KIMI_CODE_HOME"] = str(self.home / ".kimi-code")
        for key in ("ZCODE_PERSONAL_PROVIDER_CONFIG_FILE", "ZCODE_BUILTIN_PROVIDER_CONFIG_FILE",
                    "CAST_TEST_METHODS", "CAST_TEST_REJECT"):
            os.environ.pop(key, None)

    def test_subdirectory_diff_and_repository_snapshot(self):
        root = self.home / "仓库"
        child = root / "待审 模块"
        child.mkdir(parents=True)
        sibling = root / "其他.txt"
        target = child / "本地.txt"

        def git(*args):
            proc = subprocess.run(["git", "-C", str(root), "-c", "user.name=Fixture",
                                   "-c", "user.email=fixture@example.invalid", *args],
                                  capture_output=True, encoding="utf-8", errors="replace")
            self.assertEqual(proc.returncode, 0, proc.stderr)

        git("init", "-q")
        for path in (target, sibling):
            path.write_text("initial\n", encoding="utf-8")
        git("add", ".")
        git("commit", "-qm", "测试基线")
        for path in (target, sibling):
            path.write_text("committed-" + path.stem, encoding="utf-8")
        git("commit", "-qam", "测试提交")
        sibling.write_text("outside", encoding="utf-8")
        (root / "无关.txt").write_text("untracked-outside", encoding="utf-8")
        folder = str(child)
        self.assertEqual(cast.collect_diff(folder, "审查", None), ("", None))
        with self.assertRaisesRegex(cast.Fail, "没有改动"):
            cast.collect_diff(folder, "审查", "HEAD")
        target.write_text("inside", encoding="utf-8")
        (child / "新建.txt").write_text("new-local", encoding="utf-8")
        for base in (None, "HEAD", "HEAD~1"):
            diff, temporary = cast.collect_diff(folder, "审查", base)
            self.assertIsNone(temporary)
            self.assertIn("本地.txt", diff)
            self.assertNotIn("其他.txt", diff)
            self.assertNotIn("outside", diff)
            self.assertEqual("new-local" in diff, base != "HEAD~1")
        _, before = cast.snapshot(folder)
        self.assertTrue(all(stat is not None for _, stat in before.values()))
        target.write_text("edited inside again", encoding="utf-8")
        sibling.write_text("also edited outside", encoding="utf-8")
        _, after = cast.snapshot(folder)
        self.assertEqual(set(cast.touched(before, after)), {"待审 模块/本地.txt", "其他.txt"})

    def test_failure_empty_answer_and_guard_check_before_success(self):
        work = self.home / "只读目录"
        work.mkdir()
        self.prepare_zcode()
        for mode in ("timeout", "empty", "changed", "warning"):
            with self.subTest(mode=mode):
                cast.note_failure("kimi", "上次失败")

                def respond(*args, **kwargs):
                    if mode != "warning":
                        (work / (mode + ".txt")).write_text("模拟变化", encoding="utf-8")
                    if mode == "timeout":
                        raise cast.Fail("模拟超时")
                    return {"answer": "" if mode == "empty" else "本轮回复", "session": "s",
                            "problems": ["没有正常答完"] if mode == "warning" else []}

                out, err = io.StringIO(), io.StringIO()
                with patch.object(cast, "call", side_effect=respond), contextlib.redirect_stdout(out), \
                        contextlib.redirect_stderr(err), self.assertRaises((cast.Fail, SystemExit)) as raised:
                    cast.run(["review", str(work), "检查", "--to", "kimi", "--force"])
                failed = mode in ("timeout", "empty")
                self.assertEqual(raised.exception.code, 2 if failed else 3)
                self.assertIn("没有正常答完" if mode == "warning" else mode + ".txt", err.getvalue())
                self.assertNotIn("kimi", cast.load()["tested"])
                if not failed:
                    state = cast.load_state()
                    self.assertEqual(state["rounds"]["kimi:s"], 1)
                    self.assertEqual(state["failed"]["kimi"]["why"], "上次失败")
                    self.assertTrue(out.getvalue().rstrip().endswith("[会话 ID：kimi:s]"))

    def test_structured_errors_distinguish_uncertain_and_do_not_leak_content(self):
        for failure, status in ((cast.Fail("错误正文"), "failed"), (cast.Uncertain("保密内容"), "uncertain")):
            out = io.StringIO()
            with patch.object(sys, "argv", ["cast.py", "run", "--json"]), patch.object(cast.signal, "signal"), \
                    patch.dict(cast.COMMANDS, {"run": Mock(side_effect=failure)}), \
                    contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as raised:
                cast.main()
            self.assertEqual(raised.exception.code, 2)
            self.assertEqual(json.loads(out.getvalue()), {"status": status})

    def test_native_permissions_follow_scene_even_on_resume(self):
        for write in (False, True):
            sandbox = "workspace-write" if write else "read-only"
            for resume in (None, "previous"):
                with self.subTest(write=write, resume=resume):
                    def answer(args, **kwargs):
                        self.assertEqual(args[args.index("--sandbox") + 1], sandbox)
                        if resume:
                            self.assertLess(args.index("--sandbox"), args.index("resume"))
                        kwargs["stderr"].write(f"sandbox: {sandbox}\n")
                        Path(args[args.index("-o") + 1]).write_text("完成", encoding="utf-8")
                        return 0, ""

                    with patch.object(cast, "_run_subprocess", side_effect=answer):
                        result = cast.call_codex({"cmd": ["codex"]}, "", "", str(self.home), "检查",
                                                 write, resume, io.StringIO(), 0)
                    self.assertEqual(result["answer"], "完成")
                    self.assertFalse(result["problems"])
                    with patch.object(cast, "_run_subprocess", return_value=(0, '{"result":"完成"}')) as cli:
                        cast.call_claude({"cmd": ["claude"]}, "", "", str(self.home), "检查",
                                         write, resume, io.StringIO(), 0)
                    args = cli.call_args.args[0]
                    self.assertNotIn("bypassPermissions", args)
                    self.assertEqual(args[args.index("--permission-mode") + 1], "acceptEdits" if write else "plan")
                    if not write:
                        self.assertEqual(set(args[args.index("--tools") + 1].split(",")), {"Read", "Glob", "Grep"})
                        self.assertIn("--strict-mcp-config", args)

    def test_configured_permission_bypass_is_not_launched(self):
        for kind, flags in (("codex", ["--dangerously-bypass-approvals-and-sandbox"]),
                            ("claude", ["--permission-mode", "bypassPermissions"]),
                            ("claude", ["--dangerously-skip-permissions"])):
            with self.subTest(kind=kind, flags=flags), patch.object(cast, "_run_subprocess") as launch:
                with self.assertRaises(cast.Fail) as raised:
                    cast.CALL[kind]({"cmd": [kind, *flags]}, "", "", str(self.home), "只读审查",
                                    False, None, io.StringIO(), 0)
                self.assertEqual(raised.exception.code, 1)
                launch.assert_not_called()

    def test_nonzero_exit_discards_partial_reply_and_records_failure(self):
        folder = self.home / "候选"
        folder.mkdir()
        cast.save({"members": {"codex": {"kind": "codex", "cmd": ["codex"]}}, "scenes": {}, "tested": {}})

        def partial(args, **kwargs):
            Path(args[args.index("-o") + 1]).write_text("部分答案", encoding="utf-8")
            (folder / "部分写入.txt").write_text("未完成", encoding="utf-8")
            kwargs["stderr"].write("sandbox: workspace-write\nsession id: invalid\n")
            return 7, "部分答案"

        out, err = io.StringIO(), io.StringIO()
        with patch.object(cast, "_run_subprocess", side_effect=partial), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(err), self.assertRaisesRegex(cast.Fail, "退出码 7") as raised:
            cast.run(["work", str(folder), "改动", "--to", "codex"])
        self.assertEqual(raised.exception.code, 2)
        self.assertIn("部分写入.txt", err.getvalue())
        self.assertNotIn("部分答案", out.getvalue() + err.getvalue() + str(cast.load_state()))
        self.assertIn("codex", cast.load_state()["failed"])
        self.assertFalse(cast.load_state()["rounds"])
        self.assertFalse(cast.load()["tested"])
        self.assertFalse(list(self.home.glob("cast-answer.*")))

    def test_nonzero_exit_rejects_valid_looking_json(self):
        for kind in ("claude", "agy", "zcode", "openclaw"):
            response = '{"result":"完成","response":"完成","final":"完成"}'
            with self.subTest(kind=kind), patch.object(cast, "_run_subprocess", return_value=(9, response)), \
                    self.assertRaisesRegex(cast.Fail, "退出码 9"):
                cast.CALL[kind]({"kind": kind, "cmd": [kind]}, "", "", str(self.home), "检查",
                                False, None, io.StringIO(), 0)

    def test_zcode_external_diff_keeps_large_context_preference(self):
        events, _ = self.prepare_zcode()
        rows = json.loads(os.environ["CAST_TEST_CATALOG"])[:2]
        os.environ["CAST_TEST_CATALOG"] = json.dumps(rows)
        work = self.home / "外置差异"
        work.mkdir()
        for size in (59999, 60001, 180000):
            with self.subTest(size=size):
                attachment = cast._format_diff_attachment("a" * size, "本地测试")
                self.assertEqual(bool(attachment[1]), size > 60000)
                with patch.object(cast, "collect_diff", return_value=attachment), \
                        contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as progress:
                    cast.run(["ask", str(work), "中文测试", "--to", "zcode", "--model", "auto", "--diff", "HEAD"])
                # 模拟服务端已核对实际收到的型号，这里还要核对用户看到的选择与理由。
                self.assertIn("平台乙 → shared", progress.getvalue())
                self.assertEqual("外置差异优先大上下文" in progress.getvalue(), size > 60000)
                if attachment[1]:
                    self.assertFalse(Path(attachment[1]).exists())
        self.assertEqual(events.read_text().splitlines().count("session/send"), 3)

    def test_zcode_platform_models_and_real_session_take_precedence(self):
        root = self.home / ".zcode"
        personal = root / "v2/provider_config.json"
        personal.parent.mkdir(parents=True)
        providers = [
            {"providerId": "a", "providerName": "平台甲", "config": {"access": {"apiKey": "DO_NOT_PRINT"},
             "api": {"baseUrl": "https://invalid.local"}, "personalModelIds": ["shared"], "modelOrder": ["shared"]}},
            {"providerId": "b", "providerName": "平台乙", "templateId": "template", "config": {"modelOrder": ["shared"]}},
        ]
        rules = [{"providerId": "a", "modelId": "shared", "config": {"properties": {"contextWindow": 65536}}},
                 {"providerId": "b", "modelId": "shared", "config": {"enabled": True, "properties": {"contextWindow": 128000}}}]
        data = {"providerConfigRules": {"providerRules": providers}, "modelConfigRules": {"providerModelRules": rules}}
        personal.write_text(json.dumps({"config": data}), encoding="utf-8")
        bundled = self.home / "builtin.json"
        bundled.write_text(json.dumps({"config": {
            "providerConfigRules": {"templateRules": [{"templateId": "template", "config": {"builtinModelIds": ["shared", "off"]}}]},
            "modelConfigRules": {"templateModelRules": [
                {"templateId": "template", "modelId": m, "config": {"enabled": False}} for m in ("shared", "off")
            ]},
        }}), encoding="utf-8")
        os.environ["ZCODE_BUILTIN_PROVIDER_CONFIG_FILE"] = str(bundled)
        member = {"kind": "zcode", "cmd": ["zcode"]}
        cast.save({"members": {"zcode": member}, "scenes": {}, "tested": {}})
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cast.models(["zcode", "--scene", "work"])
        text = out.getvalue()
        self.assertIn("未确认", text)
        self.assertEqual(text.count("平台甲 → shared"), 1)
        self.assertIn("平台甲 → shared | 上下文 65,536", text)
        self.assertIn("平台乙 → shared | 上下文 128,000 tokens（已启用）", text)
        self.assertIn("平台乙 → off（已停用）", text)
        self.assertNotIn("DO_NOT_PRINT", text)
        self.assertNotIn("invalid.local", text)
        data["defaultModelSelection"] = {"providerId": "a", "modelId": "shared"}
        personal.write_text(json.dumps({"config": data}), encoding="utf-8")
        self.assertIn("配置默认 平台甲", cast._model_details(member, "", "", str(self.home))[0])
        db = root / "cli/db/db.sqlite"
        db.parent.mkdir(parents=True)
        with contextlib.closing(sqlite3.connect(db)) as conn:
            conn.execute("CREATE TABLE session_entry(session_id, type, time_updated, data)")
            for session, pid in [("this", "b"), ("other", "a")]:
                selection = {"providerId": pid, "modelId": "shared", "options": {"reasoningLevel": "max"}}
                conn.execute("INSERT INTO session_entry VALUES (?, 'runtime/model_selection', 1, ?)",
                             (session, json.dumps({"modelSelection": selection})))
            conn.commit()
        active = cast._model_details(member, "", "", str(self.home), "this", after=True)
        self.assertEqual(len(active), 1)
        self.assertIn("会话记录 平台乙", active[0])
        self.assertIn("深度 max", active[0])
        self.assertEqual(cast._model_details(member, "", "", str(self.home), "unrelated", after=True), [])

    def prepare_zcode(self):
        script = self.home / "会话.py"
        script.write_text(ZCODE_SERVER, encoding="utf-8")
        config = {"members": {"zcode": {"kind": "zcode", "cmd": [sys.executable, "-I", "-X", "utf8", str(script)]},
                              "kimi": {"kind": "acp", "cmd": ["kimi", "acp"]}}, "scenes": {}, "tested": {}}
        cast.save(config)
        rows = [
            {"ref": {"providerId": "a", "modelId": "shared"}, "providerLabel": "平台甲", "contextWindow": 32000,
             "maxOutputTokens": 4096, "reasoning": {"levels": [{"value": "low"}], "defaultLevel": "low"}},
            {"ref": {"providerId": "b", "modelId": "shared"}, "providerLabel": "平台乙", "contextWindow": 128000,
             "maxOutputTokens": 16384, "reasoning": {"levels": [{"value": "high"}], "defaultLevel": "high"},
             "properties": {"inputFormat": {"supportsImage": True}}},
            {"ref": {"providerId": "a", "modelId": "long"}, "providerLabel": "平台甲", "contextWindow": 256000},
            {"ref": {"providerId": "b", "modelId": "off"}, "providerLabel": "平台乙", "enabled": False,
             "contextWindow": 999999},
        ]
        events = self.home / "events.txt"
        os.environ["CAST_TEST_METHODS"] = str(events)
        os.environ["CAST_TEST_CATALOG"] = json.dumps(rows)
        return events, {"current": rows[0]["ref"], "available": rows}

    def test_zcode_model_ranking_uses_task_and_respects_limits(self):
        _, catalog = self.prepare_zcode()
        for task, provider, effort, pid, model in [
            ("简单解释", "", "", "a", "shared"), ("分析截图", "", "", "b", "shared"),
            ("定位复杂根因", "", "", "b", "shared"), ("复核", "", "high", "b", "shared"),
            ("整理长文", "", "", "a", "long"), ("详细报告", "", "", "b", "shared"),
            ("整理长文", "平台乙", "", "b", "shared"), ("简单解释", "b", "", "b", "shared"),
        ]:
            with self.subTest(task=task, provider=provider):
                choice, detail = cast._zcode_choose(catalog, {"task": task, "provider": provider}, "auto", effort, task)
                self.assertEqual((choice["providerId"], choice["modelId"]), (pid, model))
                self.assertIn("自动选择", detail)
        for opts, model, effort in [
            ({}, "shared", ""), ({"provider": "平台甲"}, "off", ""), ({"provider": "不存在"}, "auto", ""),
            ({"provider": "a", "task": "分析图片"}, "auto", ""), ({"firm": True}, "auto", "max"),
        ]:
            with self.assertRaises(cast.Fail):
                cast._zcode_choose(catalog, opts, model, effort, "中文测试")
        catalog["available"][1]["providerLabel"] = "平台甲"
        with self.assertRaisesRegex(cast.Fail, "平台重名"):
            cast._zcode_choose(catalog, {"provider": "平台甲"}, "auto", "", "")

    def test_zcode_preview_and_scene_overrides(self):
        events, _ = self.prepare_zcode()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            cast.set_scene(["ask", "--for", "zcode", "--provider", "平台甲", "--model", "long"])
            cast.models(["zcode", "--cwd", str(self.home), "--scene", "ask", "--provider", "平台乙",
                         "--model", "auto", "--task", "分析截图"])
        self.assertIn("[选模预览] 平台乙 → shared", out.getvalue())
        self.assertIn("图片输入", out.getvalue())
        self.assertEqual(events.read_text().splitlines(), ["session/create"])
        self.assertEqual(cast.how(cast.load(), cast.scene_of("ask"), "zcode")[:2], ("平台甲", "long"))
        with contextlib.redirect_stdout(io.StringIO()):
            cast.set_scene(["ask", "--for", "zcode", "--provider", "default", "--model", "default"])
        self.assertEqual(cast.load()["scenes"], {})
        with self.assertRaisesRegex(cast.Fail, "只适用于 ZCode"):
            cast.models(["kimi", "--provider", "平台甲"])
        with self.assertRaisesRegex(cast.Fail, "只适用于 ZCode"):
            cast.set_scene(["ask", "--for", "kimi", "--provider", "平台甲"])

    def test_zcode_run_automatic_and_manual_resume(self):
        events, _ = self.prepare_zcode()
        workspace = self.home / "只读项目"
        workspace.mkdir()
        with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as progress:
            cast.run(["ask", str(workspace), "中文测试，分析截图", "--to", "zcode", "--model", "auto"])
            cast.run(["ask", str(workspace), "中文测试", "--resume", "zcode:sess_z",
                      "--provider", "平台乙", "--model", "shared", "--effort", "high"])
        self.assertEqual(out.getvalue().count("本轮回执"), 2)
        self.assertNotIn("旧回复", out.getvalue())
        self.assertNotIn("内部内容", out.getvalue())
        self.assertIn("选模确认", progress.getvalue())
        self.assertIn("本轮回复已核对 平台乙 → shared", progress.getvalue())
        self.assertIn("session/resume", events.read_text().splitlines())
        self.assertIn("session/setMode", events.read_text().splitlines())
        self.assertEqual(events.read_text().splitlines().count("session/send"), 2)
        self.assertNotIn("task", self.config.read_text(encoding="utf-8"))

    def test_zcode_no_fallback_on_ambiguity_switch_failure_or_stale_reply(self):
        events, _ = self.prepare_zcode()
        with tempfile.TemporaryFile("w+", encoding="utf-8") as log, contextlib.redirect_stderr(io.StringIO()):
            for fault, provider, reason in [("", "", "模型重名"), ("switch", "b", "未确认指定"),
                                            ("reply", "b", "未采纳"), ("stale", "b", "新回复")]:
                with self.subTest(fault=fault), self.assertRaisesRegex(cast.Fail, reason):
                    os.environ["CAST_TEST_REJECT"] = fault
                    cast.call(cast.load(), "zcode", cast.scene_of("ask"), str(self.home), "中文测试", False, None,
                              log, {"model": "shared", "provider": provider}, me="codex")
        self.assertEqual(events.read_text().splitlines().count("session/setModel"), 3)
        self.assertEqual(events.read_text().splitlines().count("session/send"), 2)

    def test_zcode_work_does_not_grant_extra_permissions(self):
        self.prepare_zcode()
        os.environ["CAST_TEST_REJECT"] = "permission"
        with tempfile.TemporaryFile("w+", encoding="utf-8") as log, contextlib.redirect_stderr(io.StringIO()):
            result = cast.call(cast.load(), "zcode", cast.scene_of("work"), str(self.home), "中文测试", True, None,
                               log, {"provider": "b", "model": "shared"})
        self.assertIn("额外授权", result["problems"][0])

    def test_acp_preview_does_not_send_prompt_or_apply_requests(self):
        assistant = self.home / "assistant.py"
        assistant.write_text(ASSISTANT, encoding="utf-8")
        member = {"kind": "acp", "cmd": [sys.executable, "-I", "-X", "utf8", str(assistant), "acp"]}
        cast.save({"members": {"kimi": member}, "scenes": {}, "tested": {}})
        events = self.home / "events.txt"
        os.environ["CAST_TEST_METHODS"] = str(events)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cast.models(["kimi", "--scene", "review", "--model", "alpha/small", "--cwd", str(self.home)])
        self.assertEqual(events.read_text().splitlines(), ["initialize", "session/new"])
        self.assertIn("请求模型 alpha/small", out.getvalue())
        self.assertIn("模型 alpha/full | 深度 low", out.getvalue())
        self.assertIn("ACP 输入 image", out.getvalue())
        self.assertEqual(cast.load()["tested"], {})
        with tempfile.TemporaryFile("w+", encoding="utf-8") as log, contextlib.redirect_stderr(io.StringIO()) as progress:
            cast.call(cast.load(), "kimi", cast.scene_of("review"), str(self.home), "中文测试", False, None, log,
                      {"model": "alpha/small"}, me="codex")
        self.assertIn("模型 alpha/small | 深度 high", progress.getvalue())
        self.assertEqual(events.read_text().splitlines().count("session/prompt"), 1)
        os.environ["CAST_TEST_REJECT"] = "1"
        with tempfile.TemporaryFile("w+", encoding="utf-8") as log, self.assertRaises(cast.Fail):
            cast.call(cast.load(), "kimi", cast.scene_of("ask"), str(self.home), "中文测试", False, None, log,
                      {"model": "alpha/small"}, me="codex")
        self.assertEqual(events.read_text().splitlines().count("session/prompt"), 1)

    def test_acp_readonly_permissions_and_reply_scope(self):
        decisions = []

        @contextlib.contextmanager
        def rpc(cmd, env, folder, log, deadline, receive):
            def chunk(sid, text):
                update = {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}
                receive({"method": "session/update", "params": {"sessionId": sid, "update": update}}, decisions.append)

            def request(method, params):
                if method == "initialize":
                    return {"agentCapabilities": {"sessionCapabilities": {"resume": {}}}}
                if method == "session/resume":
                    chunk("one", "历史回答")
                    options = [{"id": "model", "currentValue": "已选模型", "options": []}]
                    receive({"method": "session/update", "params": {"sessionId": "one", "update": {
                        "sessionUpdate": "config_option_update", "configOptions": options}}}, decisions.append)
                    return {}
                self.assertEqual(method, "session/prompt")
                for sid, kind, choice in [("one", "edit", "allow_once"), ("one", "delete", "allow_always"),
                                          ("one", "read", "allow_always"), ("one", "execute", "allow_once"),
                                          ("two", "read", "allow_once"), ("one", "read", "allow_once")]:
                    request_data = {"sessionId": sid, "toolCall": {"kind": kind},
                                    "options": [{"kind": choice, "optionId": choice}]}
                    receive({"id": len(decisions), "method": "session/request_permission", "params": request_data},
                            decisions.append)
                chunk("two", "无关回答")
                chunk("one", "本轮回答")
                return {"stopReason": "end_turn"}
            yield request, None

        with patch.object(cast, "_stdio_rpc", rpc):
            result = cast.call_acp({"cmd": ["模拟"]}, "", "", str(self.home), "只读", False, "one", io.StringIO(), 0)
        self.assertEqual(result["answer"], "本轮回答")
        self.assertEqual(result["current"]["model"], "已选模型")
        self.assertTrue(result["problems"])
        self.assertEqual([item["result"]["outcome"]["outcome"] for item in decisions],
                         ["cancelled"] * 5 + ["selected"])
        decisions.clear()
        with patch.object(cast, "_stdio_rpc", rpc):
            result = cast.call_acp({"cmd": ["模拟"]}, "", "", str(self.home), "写入", True, "one", io.StringIO(), 0)
        self.assertTrue(result["problems"])
        self.assertEqual([item["result"]["outcome"]["outcome"] for item in decisions],
                         ["selected", "cancelled", "cancelled", "selected", "cancelled", "selected"])
        decisions.clear()
        with patch.object(cast, "_stdio_rpc", rpc):
            cast.call_acp({"cmd": ["模拟"], "edits_only": True}, "", "", str(self.home), "自动实施",
                          True, "one", io.StringIO(), 0)
        self.assertEqual([item["result"]["outcome"]["outcome"] for item in decisions],
                         ["cancelled"] * 5 + ["selected"])

    def test_acp_automatic_write_matches_tool_id_and_local_path(self):
        results = []

        @contextlib.contextmanager
        def rpc(cmd, env, folder, log, deadline, receive):
            def request(method, params):
                if method == "initialize":
                    return {"agentCapabilities": {}}
                if method == "session/new":
                    return {"sessionId": "one"}
                self.assertEqual(method, "session/prompt")
                for n, (kind, sid, ref, path) in enumerate([
                    ("edit", "one", "0", "a.txt"), ("edit", "two", "1", "a.txt"),
                    ("edit", "one", "9", "a.txt"), ("edit", "one", "3", "../escape"),
                    ("execute", "one", "4", "a.txt"), ("delete", "one", "5", "a.txt"),
                ]):
                    update = dict(sessionUpdate="tool_call", toolCallId=str(n), kind=kind)
                    receive(dict(method="session/update", params=dict(sessionId=sid, update=update)), results.append)
                    asked = dict(toolCallId=ref, title="Write", locations=[dict(path=path)])
                    opts = [dict(kind="allow_once", optionId="once")]
                    receive(dict(method="session/request_permission", id=n,
                                 params=dict(sessionId="one", toolCall=asked, options=opts)), results.append)
                return {"stopReason":"end_turn"}
            yield request, None

        with patch.object(cast, "_stdio_rpc", rpc):
            cast.call_acp({"cmd":["模拟"], "edits_only":True}, "", "", str(self.home), "写入",
                          True, None, io.StringIO(), 0)
        self.assertEqual([item["result"]["outcome"]["outcome"] for item in results],
                         ["selected"] + ["cancelled"] * 5)

    def test_acp_session_open_keeps_matching_options_after_foreign_update(self):
        @contextlib.contextmanager
        def rpc(cmd, env, folder, log, deadline, receive):
            def request(method, params):
                if method == "initialize":
                    return {}
                self.assertEqual(method, "session/new")
                for sid, model in ((first_sid, "expected"), ("other", "foreign")):
                    options = [{"id": "model", "currentValue": model, "options": [{"value": model}]}]
                    data = {"update": {"sessionUpdate": "config_option_update", "configOptions": options}}
                    if sid:
                        data["sessionId"] = sid
                    receive({"method": "session/update", "params": data}, None)
                return {"sessionId": "ours"}
            yield request, None

        for first_sid in ("ours", None):
            with self.subTest(sid=first_sid), patch.object(cast, "_stdio_rpc", rpc):
                reply = cast.call_acp({"cmd": ["模拟"]}, "", "", str(self.home), None, False, None, io.StringIO(), 0)
                self.assertEqual(reply["current"]["model"], "expected")
                self.assertEqual(reply["info"]["model"], ["expected"])

    def test_acp_resume_explicit_request_and_presets(self):
        script = self.home / "模拟客户端.py"
        script.write_text(ASSISTANT, encoding="utf-8")
        events = self.home / "events.txt"
        os.environ["CAST_TEST_METHODS"] = str(events)
        member = {"kind": "acp", "cmd": [sys.executable, "-I", "-X", "utf8", str(script), "acp"],
                  "model": "default-model", "effort": "high"}
        config = {"members": {"kimi": member}, "scenes": {}, "tested": {}}
        for once in ({"model": "new"}, {"effort": "high"}):
            with self.subTest(once=once), tempfile.TemporaryFile("w+", encoding="utf-8") as log, \
                    self.assertRaisesRegex(cast.Fail, "未发送"):
                cast.call(config, "kimi", None, str(self.home), "中文测试", False, "sess_k", log, once)
        self.assertNotIn("session/prompt", events.read_text().splitlines())
        with contextlib.redirect_stderr(io.StringIO()) as err, tempfile.TemporaryFile("w+", encoding="utf-8") as log:
            reply = cast.call(config, "kimi", None, str(self.home), "中文测试", False, "sess_k", log, me="kimi")
        self.assertIn("沿用", err.getvalue())
        self.assertEqual(reply["answer"], "Kimi 正文")
        self.assertEqual(events.read_text().splitlines().count("session/prompt"), 1)

    def test_acp_missing_switch_report_warns_even_for_current_member(self):
        @contextlib.contextmanager
        def rpc(cmd, env, folder, log, deadline, receive):
            def request(method, params):
                if method == "session/new":
                    return {"sessionId": "one", "configOptions": [
                        {"id": "model", "currentValue": "old", "options": [{"value": "new"}]}]}
                if method == "session/prompt":
                    update = {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "回答"}}
                    receive({"method": "session/update", "params": {"update": update}}, None)
                return {}
            yield request, None

        with patch.object(cast, "_stdio_rpc", rpc), contextlib.redirect_stderr(io.StringIO()) as err:
            reply = cast.call_acp({"cmd": ["模拟"]}, "new", "", str(self.home), "测试", False, None, io.StringIO(), 0)
        self.assertEqual(reply["answer"], "回答")
        self.assertIn("未回报", err.getvalue())
        self.assertIn("new", err.getvalue())

    def test_current_agent_skips_model_probe(self):
        member = {"kind": "claude", "cmd": ["claude"]}
        cfg = {"members": {"claude": member}, "scenes": {}, "tested": {}}
        with patch.dict(cast.CALL, claude=Mock(return_value={"answer": "ok"})), patch.object(cast, "_model_details") as probe:
            cast.call(cfg, "claude", None, str(self.home), "本机", False, None, io.StringIO(), me="claude")
            probe.assert_not_called()
            cast.call(cfg, "claude", None, str(self.home), "其他", False, None, io.StringIO(), me="codex")
            probe.assert_called_once()

    def test_native_model_overrides_and_missing_metadata(self):
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.home)
        os.environ.pop("ANTHROPIC_MODEL", None)
        (self.home / "settings.json").write_text(json.dumps({
            "env": {"ANTHROPIC_MODEL": "local-default", "ANTHROPIC_AUTH_TOKEN": "DO_NOT_PRINT"}
        }), encoding="utf-8")
        member = {"kind": "claude", "cmd": ["claude"], "model": "member-default"}
        cfg = {"members": {"claude": member}, "tested": {},
               "scenes": {"work": {"set": {"claude": {"model": "scene-default", "effort": "medium"}}}}}
        cast.save(cfg)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cast.models(["claude", "--scene", "work", "--cwd", str(self.home), "--model", "once"])
        self.assertIn("模型 once | 深度 medium", out.getvalue())
        self.assertNotIn("DO_NOT_PRINT", out.getvalue())
        self.assertEqual(cast.load(), cfg)
        self.assertIn("local-default", cast._model_details(member, "", "", str(self.home))[0])
        (self.home / "settings.json").write_text("{", encoding="utf-8")
        self.assertIn("未确认", cast._model_details(member, "", "", str(self.home))[0])

    @unittest.skipUnless(sys.version_info >= (3, 11), "旧版 Python 标准库没有 tomllib")
    def test_kimi_uses_session_model_for_context_not_config_default(self):
        root = self.home / ".kimi-code"
        root.mkdir()
        (root / "config.toml").write_text(
            'default_model = "platform/other"\n[models."platform/active"]\n'
            'provider = "platform"\nmax_context_size = 1048576\ncapabilities = ["image_in", "tool_use"]\n'
            '[models."platform/other"]\nmax_context_size = 64000\n', encoding="utf-8",
        )
        member = {"kind": "acp", "cmd": ["kimi", "acp"]}
        current = {"model": "platform/active", "effort": "high"}
        details = cast._model_details(member, "", "", str(self.home), acp=current)[0]
        self.assertIn("1,048,576", details)
        self.assertIn("tool_use", details)
        self.assertNotIn("64,000", details)

    def test_windows_setup_finds_both_and_preserves_custom_commands(self):
        cli = self.home / "自定义安装" / "resources/glm/zcode.cjs"
        kimi = self.home / "AppData/Roaming/npm/kimi.cmd"
        for path in (cli, kimi):
            path.parent.mkdir(parents=True)
            path.touch()
        reg = Mock(KEY_READ=1, KEY_WOW64_64KEY=2, KEY_WOW64_32KEY=4)
        reg.OpenKey.side_effect = lambda root, key, *args: contextlib.nullcontext(key)
        reg.QueryInfoKey.return_value = (2, 0, 0)
        reg.EnumKey.side_effect = lambda root, idx: idx

        def query(app, key):
            if app == 0:
                raise FileNotFoundError
            return {"DisplayName": "ZCode 4.2.0", "InstallLocation": str(cli.parents[2])}[key], 1

        reg.QueryValueEx.side_effect = query
        agents = [a for a in cast.load_agents_registry() if a["id"] in ("kimi", "zcode")]
        with patch.dict(sys.modules, winreg=reg), patch.object(os, "name", "nt"), \
                patch.object(cast, "load_agents_registry", return_value=agents), \
                patch.object(cast.shutil, "which", return_value=None), contextlib.redirect_stdout(io.StringIO()):
            cast.setup([])
            config = cast.load()
            self.assertEqual(config["members"]["zcode"]["cmd"], [str(cli)])
            self.assertEqual(config["members"]["kimi"]["cmd"][1:], ["acp"])
            self.assertTrue(os.path.samefile(cast.newest(config["members"]["kimi"]["cmd"][0]), kimi))
            config["members"]["zcode"]["cmd"] = [sys.executable, "custom"]
            config["members"]["kimi"]["cmd"] = ["missing-kimi"]
            config["scenes"]["ask"] = {"order": ["kimi", "zcode"]}
            cast.save(config)
            cast.setup([])
            repaired = cast.load()
            self.assertEqual(repaired["members"]["zcode"]["cmd"], [sys.executable, "custom"])
            self.assertEqual(repaired["members"]["kimi"]["cmd"][1:], ["acp"])
            self.assertEqual(repaired["scenes"], config["scenes"])

    def test_windows_desktop_exe_resolves_to_bundled_cli(self):
        desktop = self.home / "ZCode.exe"
        cli = self.home / "resources/glm/zcode.cjs"
        cli.parent.mkdir(parents=True)
        desktop.touch()
        cli.touch()
        zcode = next(a for a in cast.load_agents_registry() if a["id"] == "zcode")
        with patch.object(os, "name", "nt"), patch.object(cast, "load_agents_registry", return_value=[zcode]), \
                patch.object(cast.shutil, "which", side_effect=lambda name: str(desktop) if name == "zcode" else None), \
                contextlib.redirect_stdout(io.StringIO()):
            cast.setup([])
            cmd = cast.load()["members"]["zcode"]["cmd"]
            self.assertEqual(cmd, [str(cli)])
            self.assertEqual(cast._normalize_launch_cmd(cmd), ["node", str(cli)])

    def test_host_identity_and_explicit_override(self):
        config = {"members": {"kimi": {}, "zcode": {}, "codex": {}}}
        for key, name in [("KIMI_CODE_SESSION_ID", "kimi"), ("KIMI_SESSION_ID", "kimi"), ("ZCODE_SESSION_ID", "zcode")]:
            with self.subTest(key=key), patch.dict(os.environ, {key: "session", "CODEX_THREAD_ID": "parent"}):
                self.assertEqual(cast.detect_me(config), name)
                self.assertEqual(cast.detect_me(config, "codex"), "codex")
                self.assertIsNone(cast.detect_me(config, "none"))
                self.assertNotIn(key, cast.environment({}))

    def test_zcode_and_kimi_round_trip_without_real_accounts(self):
        work = self.home / "独立 目录"
        work.mkdir()
        assistant = self.home / "assistant.py"
        assistant.write_text(ASSISTANT, encoding="utf-8")
        base = [sys.executable, "-I", "-X", "utf8", str(assistant)]
        members = {a["id"]: {"kind": a["kind"], "cmd": base + a.get("args", [])}
                   for a in cast.load_agents_registry() if a["id"] in ("zcode", "kimi")}
        cast.save({"members": members, "scenes": {}, "tested": {}})
        for key, expected, extra in [
            ("KIMI_CODE_SESSION_ID", "ZCode 正文", []),
            ("ZCODE_SESSION_ID", "Kimi 正文", []),
            ("ZCODE_SESSION_ID", "Kimi 正文", ["--resume", "kimi:sess_k"]),
            ("CODEX_THREAD_ID", "Kimi 正文", ["--to", "kimi"]),
            ("CODEX_THREAD_ID", "ZCode 正文", ["--to", "zcode"]),
        ]:
            result = subprocess.run(
                [sys.executable, "-B", str(ENTRY), "run", "ask", str(work), "中文测试", *extra],
                env={**os.environ, key: "session"}, capture_output=True, text=True, encoding="utf-8", timeout=25,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(expected, result.stdout)
            self.assertIn("[模型详情]", result.stderr)
            if "--resume" in extra:
                self.assertIn("older/resumed", result.stderr)
        self.assertEqual(set(cast.load()["tested"]), {"kimi", "zcode"})
        self.assertEqual(list(work.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
