"""在临时配置和工作目录中验证 ZCode 与 Kimi 的发现、宿主识别和互调。"""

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


ENTRY = Path(__file__).resolve().parents[2] / "skills" / "agent-cast" / "cast.py"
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


class AgentCastTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="cast 中文 ")
        self.addCleanup(temporary.cleanup)
        self.home = Path(temporary.name)
        self.config = self.home / "config.json"
        env = patch.dict(os.environ, {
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
