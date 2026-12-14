"""在临时配置和工作目录中验证 ZCode 与 Kimi 的发现、宿主识别和互调。"""

import contextlib
import importlib.util
import io
import os
from pathlib import Path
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
    for line in sys.stdin:
        msg = json.loads(line)
        method, params = msg["method"], msg["params"]
        if method == "initialize":
            result = {"protocolVersion":1, "agentCapabilities":{"loadSession":True}}
        elif method in ("session/new", "session/load"):
            assert os.path.samefile(params["cwd"], os.getcwd())
            if method == "session/load":
                assert params["sessionId"] == "sess_k"
            result = {"sessionId":"sess_k"}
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
        self.assertEqual(set(cast.load()["tested"]), {"kimi", "zcode"})
        self.assertEqual(list(work.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
