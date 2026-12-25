"""分发回归仅操作临时插件树；宿主 CLI 响应在边界替换。"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

spec = importlib.util.spec_from_file_location("sync_plugin", Path(__file__).resolve().parents[1] / "sync-plugin.py")
sync = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sync)


class ScoreMigrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="评分迁移 ")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.host = sync.SkillHost("kimi", root / "kimi/skills")
        self.old = self.host.root / sync.OLD_SCORE
        self.old.mkdir(parents=True)
        (self.old / "SKILL.md").write_bytes(b"old\r\n")
        digest = hashlib.sha256(b"old\n").hexdigest()
        manifest = hashlib.sha256(f"{digest}  SKILL.md\n".encode()).hexdigest()
        plugin = root / "wenxu-ai"
        new = plugin / "skills/project-code-review"
        new.mkdir(parents=True)
        (new / "SKILL.md").write_bytes(b"review")
        for p in (patch.object(sync, "PLUGIN", plugin), patch.object(sync, "SKILLS", [new.name]),
                  patch.object(sync, "OLD_SCORE_DIGEST", manifest)):
            p.start()
            self.addCleanup(p.stop)

    def test_check_is_read_only_and_update_archives_once(self):
        before = sync.tree_state(self.host.root.parent)
        self.assertTrue(any(sync.OLD_SCORE in msg for msg in self.host.verify()))
        self.assertEqual(sync.tree_state(self.host.root.parent), before)
        self.host.sync()
        self.assertFalse(self.old.exists())
        self.assertEqual(self.host.verify(), [])
        self.host.sync()
        copies = list(self.host.root.parent.glob(f"backup-sync-*/{sync.OLD_SCORE}/SKILL.md"))
        self.assertEqual(len(copies), 1)
        self.assertEqual(copies[0].read_bytes(), b"old\r\n")

    def test_unrecognized_contents_stay_in_place(self):
        (self.old / "custom.md").write_bytes(b"local")
        before = sync.tree_state(self.old)
        with self.assertRaisesRegex(ValueError, "不一致"):
            self.host.sync()
        self.assertEqual(sync.tree_state(self.old), before)
        self.assertTrue(any(sync.OLD_SCORE in msg for msg in self.host.verify()))

    def test_incomplete_replacement_does_not_retire_score(self):
        with self.assertRaisesRegex(ValueError, "尚未完整同步"):
            sync.archive_merged_score(self.host.root, self.host.root.parent, self.host.id)
        self.assertTrue((self.old / "SKILL.md").exists())


class CodexSyncTests(unittest.TestCase):
    def test_windows_exe_and_cmd_installations_are_supported(self):
        for available in ("codex.exe", "codex.cmd"):
            with self.subTest(available=available), patch.object(sync.os, "name", "nt"), \
                 patch.object(sync.shutil, "which", side_effect=lambda name: available if name == available else None), \
                 patch.object(sync.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "{}", "")) as run:
                sync.Codex().cli("list", "--json")
                self.assertEqual(run.call_args.args[0], [available, "plugin", "list", "--json"])

    def test_same_version_update_needs_no_optional_helper_and_verifies_cache(self):
        with tempfile.TemporaryDirectory(prefix="plugin sync ") as directory:
            root = Path(directory)
            source = root / "repo/wenxu-ai"
            target = root / "installed/wenxu-ai"
            cache = root / ".codex/plugins/cache/personal/wenxu-ai/1.0.0"
            (source / ".codex-plugin").mkdir(parents=True)
            manifest = source / ".codex-plugin/plugin.json"
            manifest.write_text('{"name":"wenxu-ai","version":"1.0.0"}', encoding="utf-8")
            (source / "README.md").write_text("old", encoding="utf-8")
            shutil.copytree(source, target)
            shutil.copytree(source, cache)
            (source / "README.md").write_text("new", encoding="utf-8")
            entry = {"version":"1.0.0", "source":{"source":"local", "path":str(target)}}
            host = sync.Codex()
            before = manifest.read_bytes()
            with patch.object(sync, "PLUGIN", source), patch.object(sync, "HOME", root), \
                 patch.object(host, "installed", return_value=entry), \
                 patch.object(host, "cli", side_effect=lambda *args: (shutil.copytree(target, cache, dirs_exist_ok=True) and "updated")) as cli:
                host.sync()
                cli.assert_called_once_with("add", "wenxu-ai@personal")
                self.assertEqual(host.verify(), [])
                (cache / "README.md").write_text("stale", encoding="utf-8")
                self.assertIn("stale README.md", host.verify(), "不能把宿主未刷新缓存视为成功")
            self.assertEqual(manifest.read_bytes(), before)
            self.assertFalse((root / ".codex/skills").exists())

    def test_only_codex_does_not_initialize_unselected_hosts(self):
        codex = Mock()
        codex.verify.return_value = []
        other = Mock(side_effect=AssertionError("不应读取未选择宿主的注册文件"))
        with patch.object(sync, "HOSTS", {"codex": lambda: codex, "claude": other}), \
             patch.object(sys, "argv", ["sync-plugin.py", "--only", "codex", "--check"]):
            self.assertEqual(sync.main(), 0)
        other.assert_not_called()
        codex.sync.assert_not_called()


class DualHostTests(unittest.TestCase):
    def test_update_always_pairs_main_hosts_without_touching_other_installations(self):
        for args in ([], ["--only", "codex"], ["--only", "zcode"], ["--only", "zcode,codex,zcode"], ["--check"]):
            codex, zcode, other = Mock(), Mock(), Mock()
            codex.verify.return_value = zcode.verify.return_value = []
            hosts = {"codex": lambda: codex, "zcode": lambda: zcode, "agents": other}
            with self.subTest(args=args), patch.object(sync, "HOSTS", hosts), \
                 patch.object(sys, "argv", ["sync-plugin.py", *args]):
                self.assertEqual(sync.main(), 0)
                for host in (codex, zcode):
                    self.assertEqual(host.sync.call_count, int("--check" not in args))
                    host.verify.assert_called_once_with()
                other.assert_not_called()

    def test_one_failed_update_does_not_hide_or_skip_the_other(self):
        codex, zcode = Mock(), Mock()
        codex.sync.side_effect = RuntimeError("更新失败")
        zcode.verify.return_value = []
        with patch.object(sync, "HOSTS", {"codex": lambda: codex, "zcode": lambda: zcode}), \
             patch.object(sys, "argv", ["sync-plugin.py"]):
            self.assertEqual(sync.main(), 1)
        zcode.sync.assert_called_once_with()
        zcode.verify.assert_called_once_with()


class ZcodeSyncTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="zcode sync ")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        source = root / "repo/wenxu-ai"
        for host, version in (("codex", "1.0.0+codex.123"), ("zcode", "1.0.0")):
            directory = source / f".{host}-plugin"
            directory.mkdir(parents=True)
            sync.write_json(directory / "plugin.json", {"name": source.name, "version": version})
        self.source = source
        (source / "hooks").mkdir()
        sync.write_json(source / "hooks/hooks.json", {"hooks": {"UserPromptSubmit": [], "Stop": []}})
        for p in (patch.object(sync, "PLUGIN", source), patch.object(sync.Zcode, "root", root / "plugins")):
            p.start()
            self.addCleanup(p.stop)
        h = self.host = sync.Zcode()
        h.marketplace.mkdir(parents=True)
        sync.write_json(h.root / "known_marketplaces.json", {"marketplaces": [{"name": "local-project-docs",
                        "source": {"source": "directory", "path": str(h.marketplace.parent)}}]})
        self.other = {"name": "unrelated", "version": "2.0.0"}
        sync.write_json(h.marketplace_json, {"name": "local-project-docs", "plugins": [
            self.other, {"name": source.name, "version": "0.9.0", "source": "./wenxu-ai"}]})
        self.cache = h.cache_base / "1.0.0"
        sync.write_json(h.registry, {"plugins": [{"id": h.plugin_id, "version": "1.0.0",
                        "source": {"source": "directory", "path": str(h.marketplace)}, "installPath": str(self.cache)}]})
        self.loaded = {"id": h.plugin_id, "rootPath": str(self.cache), "enabled": True, "skillCount": len(sync.SKILLS),
                       "hookDetails": [{"event": e, "runnable": True} for e in ("UserPromptSubmit", "Stop")]}
        h.cli = Mock(side_effect=self.cli)

    def cli(self, command, *args):
        if command == "validate":
            self.assertEqual(args, (str(self.source),))
            return {"ok": True}
        if command == "update":
            self.assertEqual(args, (self.host.plugin_id,))
            shutil.copytree(self.host.marketplace, self.cache, dirs_exist_ok=True)
            return {"ok": True, "pluginId": self.host.plugin_id}
        self.assertEqual(command, "list")
        return [self.loaded]

    def test_native_update_preserves_codex_manifest_and_checks_live_hooks(self):
        h = self.host
        before = sync.tree_state(self.source), h.registry.read_bytes()
        h.sync()
        self.assertEqual(h.verify(), [])
        self.assertEqual(before, (sync.tree_state(self.source), h.registry.read_bytes()))
        self.assertEqual(sync.read_json(h.marketplace_json)["plugins"][0], self.other)
        # 宿主首次更新后会把旧版登记改为相对源路径，后续检查与同版本刷新都应成功。
        registry = sync.read_json(h.registry)
        registry["plugins"][0].update(source="./wenxu-ai", marketplace="local-project-docs")
        sync.write_json(h.registry, registry)
        self.assertEqual(h.verify(), [])
        (self.source / "README.md").write_text("新版技能", encoding="utf-8")
        h.sync()
        self.assertEqual(h.verify(), [])
        (self.cache / "README.md").write_text("旧版", encoding="utf-8")
        self.assertIn("stale README.md", h.verify())
        self.loaded["hookDetails"][0]["runnable"] = False
        self.assertTrue(any("UserPromptSubmit" in p for p in h.verify()))
        self.loaded["enabled"] = False
        self.assertTrue(any("未从目标缓存启用" in p for p in h.verify()))

    def test_wrong_source_is_rejected_before_copying(self):
        h = self.host
        entry = sync.read_json(h.registry)
        entry["plugins"][0]["source"]["path"] = str(self.source)
        sync.write_json(h.registry, entry)
        with self.assertRaisesRegex(ValueError, "插件源"):
            h.sync()
        h.cli.assert_not_called()
        self.assertFalse(any(h.marketplace.iterdir()))

    def test_mismatched_market_is_rejected_before_update(self):
        h = self.host
        sync.write_json(h.root / "known_marketplaces.json", {"marketplaces": [{"name": "local-project-docs",
                        "source": {"source": "directory", "path": str(self.source)}}]})
        with self.assertRaisesRegex(ValueError, "市场路径"):
            h.sync()
        h.cli.assert_not_called()


if __name__ == "__main__":
    unittest.main()
