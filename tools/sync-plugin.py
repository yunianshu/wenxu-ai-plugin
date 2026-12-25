#!/usr/bin/env python3
"""Sync the wenxu-ai plugin to every local AI CLI host and verify the result.

Hosts:
  zcode   本地市场 + ZCode CLI 更新安装缓存，核对加载路径和可运行钩子
  claude  full plugin: marketplace copy (+ .claude-plugin manifest) + versioned cache + registry
  codex   完整插件同步到 CLI 确认的本地源，再通过 codex plugin add 更新版本缓存
  kimi    the plugin skills copied into ~/.kimi/skills/<name>
  kimi-code  the plugin skills copied into ~/.kimi-code/skills/<name>
  opencode  the plugin skills copied into the OpenCode user skills directory
  agents  the plugin skills copied into ~/.agents/skills/<name> (shared skill dir read by ZCode and friends)

Usage:
  python3 tools/sync-plugin.py            # 更新 Codex 和 ZCode 并逐端验证
  python3 tools/sync-plugin.py --check    # 只读复核双端
  python3 tools/sync-plugin.py --check --only zcode
"""
from __future__ import annotations
import argparse
import hashlib
import json
import shutil
import subprocess
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PLUGIN = REPO / "wenxu-ai"
SKILLS = sorted(p.parent.name for p in PLUGIN.glob("skills/*/SKILL.md"))
IGNORED = {".git", "__pycache__", ".DS_Store"}
HOME = Path.home()
OLD_SCORE = "code-engineering-score"
# 合并前的六个文件，按开发指南的目录摘要算法核对完整 SHA-256。
OLD_SCORE_DIGEST = "065b583da6ff8b22ba054416b6eb6399ec5620b5082ef4ae4a34ba3b0b912370"


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def tree_state(root: Path) -> dict[str, str]:
    state = {}
    if not root.exists():
        return state
    for path in sorted(root.rglob("*")):
        if path.is_dir() or IGNORED & set(path.parts):
            continue
        state[path.relative_to(root).as_posix()] = sha256(path)
    return state


def diff_tree(expected: dict[str, str], actual_root: Path) -> list[str]:
    actual = tree_state(actual_root)
    problems = [f"missing {p}" for p in expected if p not in actual]
    problems += [f"stale {p}" for p, h in expected.items() if p in actual and actual[p] != h]
    problems += [f"extra {p}" for p in actual if p not in expected]
    return problems


def sync_tree(source: Path, target: Path):
    # 增量覆盖同源文件，保留额外内容并由 verify 报告，禁止递归删除整个安装目录。
    if source.resolve() == target.resolve():
        return
    shutil.copytree(source, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns(*IGNORED))


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def backup(root: Path, host: str, files: list[Path]):
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    dest = root / f"backup-sync-{host}-{stamp}"
    dest.mkdir(parents=True, exist_ok=True)
    for f in files:
        if f.exists():
            shutil.copy2(f, dest / f.name)
    return dest


def archive_merged_score(skills: Path, backup_root: Path, host: str):
    """仅归档已被项目审查取代的原版评分技能，保留所有自定义副本。"""
    old = skills / OLD_SCORE
    if OLD_SCORE in SKILLS or not os.path.lexists(old):
        return
    root = skills.resolve(strict=True)
    source = root / OLD_SCORE
    if (root != skills.parent.resolve(strict=True) / skills.name or skills.is_symlink()
            or not source.is_dir() or source.is_symlink() or source.resolve(strict=True) != source):
        raise ValueError(f"保留异常评分技能路径 {old}")
    review = "project-code-review"
    if review not in SKILLS or diff_tree(tree_state(PLUGIN / "skills" / review), root / review):
        raise ValueError("项目审查技能尚未完整同步，保留旧评分技能")
    manifest = hashlib.sha256()
    for path in sorted(source.rglob("*"), key=lambda p: p.relative_to(source).as_posix()):
        if path.is_symlink() or path.resolve(strict=True) != path:
            raise ValueError(f"旧评分技能含链接，保留 {old}")
        if path.is_dir():
            continue
        if not path.is_file() or path.stat().st_size > 1024 * 1024:
            raise ValueError(f"旧评分技能含未知文件，保留 {old}")
        digest = hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()
        manifest.update(f"{digest}  {path.relative_to(source).as_posix()}\n".encode("utf-8"))
    if manifest.hexdigest() != OLD_SCORE_DIGEST:
        raise ValueError(f"旧评分技能与合并前版本不一致，保留 {old}")
    parent = backup_root.resolve(strict=True)
    dest = backup(parent, host, []) / OLD_SCORE
    if dest.resolve() != dest or dest.exists() or root in dest.parents:
        raise ValueError(f"评分技能归档路径异常 {dest}")
    source.rename(dest)
    print(f"  已归档旧评分技能 {dest}")


def plugin_state(adapted: dict[str, str] | None = None) -> dict[str, str]:
    state = tree_state(PLUGIN)
    if adapted:
        state.update(adapted)
    return state


def smoke_checks(root: Path) -> list[str]:
    problems = []
    for py in sorted(root.rglob("scripts/*.py")):
        try:
            compile(py.read_text(encoding="utf-8"), str(py), "exec")
        except SyntaxError as exc:
            problems.append(f"syntax {py.name}: {exc}")
    for skill_md in sorted(root.glob("skills/*/SKILL.md")):
        text = skill_md.read_text(encoding="utf-8")
        if not (text.lstrip().startswith("---") and "name:" in text[:200] and "description:" in text[:400]):
            problems.append(f"frontmatter {skill_md.parent.name}")
    return problems


class Zcode:
    id = "zcode"
    root = HOME / ".zcode/cli/plugins"
    plugin_id = "wenxu-ai@local-project-docs"

    def __init__(self):
        self.marketplace = self.root / "marketplaces/local-project-docs/wenxu-ai"
        self.marketplace_json = self.marketplace.parent / "marketplace.json"
        self.cache_base = self.root / "cache/local-project-docs/wenxu-ai"
        self.registry = self.root / "installed_plugins.json"
        self.version = read_json(PLUGIN / ".zcode-plugin/plugin.json")["version"]

    @staticmethod
    def command() -> list[str]:
        if os.name != "nt":
            return ["zcode"]
        # Windows 自定义安装目录可能不在 PATH 中，避免误启动同名桌面程序。
        import winreg

        uninstall = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
                try:
                    with winreg.OpenKey(hive, uninstall, 0, winreg.KEY_READ | view) as apps:
                        for index in range(winreg.QueryInfoKey(apps)[0]):
                            try:
                                with winreg.OpenKey(apps, winreg.EnumKey(apps, index)) as app:
                                    name = winreg.QueryValueEx(app, "DisplayName")[0]
                                    if name.casefold().split(" ", 1)[0] != "zcode":
                                        continue
                                    path = Path(winreg.QueryValueEx(app, "InstallLocation")[0]) / "resources/glm/zcode.cjs"
                                    if path.is_absolute() and path.is_file():
                                        return ["node", str(path)]
                            except OSError:
                                continue
                except OSError:
                    continue
        shim = shutil.which("zcode.cmd")
        if not shim:
            raise RuntimeError("找不到 ZCode CLI，无法验证宿主加载结果")
        return [shim]

    def cli(self, *args):
        result = subprocess.run([*self.command(), "plugins", *args, "--json"], capture_output=True,
                                text=True, encoding="utf-8", errors="replace", timeout=120)
        if result.returncode:
            raise RuntimeError(f"ZCode plugins {args[0]} 失败，退出码 {result.returncode}")
        return json.loads(result.stdout)

    def local_entry(self):
        entries = [p for p in read_json(self.registry)["plugins"] if p["id"] == self.plugin_id]
        if len(entries) != 1:
            raise ValueError("ZCode 本地插件登记缺失或重复")
        entry = entries[0]
        # ZCode 原生更新会把登记中的绝对目录源规范化为市场内相对路径。
        source = entry.get("source")
        if isinstance(source, dict) and source.get("source") == "directory":
            source = Path(source.get("path", "")).resolve()
        elif source == "./wenxu-ai" and entry.get("marketplace") == "local-project-docs":
            source = (self.marketplace.parent / source).resolve()
        if not self.marketplace.is_dir() or source != self.marketplace.resolve():
            raise ValueError("ZCode 登记的插件源与本地市场不符")
        return entry

    def catalog(self):
        markets = read_json(self.root / "known_marketplaces.json")["marketplaces"]
        sources = [m["source"] for m in markets if m["name"] == "local-project-docs"]
        if (len(sources) != 1 or not isinstance(sources[0], dict) or sources[0].get("source") != "directory"
                or Path(sources[0]["path"]).resolve() != self.marketplace.parent.resolve()):
            raise ValueError("ZCode 实际登记的本地市场路径不匹配")
        catalog = read_json(self.marketplace_json)
        matches = [p for p in catalog["plugins"] if p["name"] == PLUGIN.name]
        if (catalog["name"] != "local-project-docs" or len(matches) != 1
                or matches[0].get("source") != "./wenxu-ai"):
            raise ValueError("ZCode 本地市场目录与目标插件不匹配")
        return catalog, matches[0]

    def sync(self):
        self.local_entry()
        catalog, listing = self.catalog()
        if not self.cli("validate", str(PLUGIN)).get("ok"):
            raise ValueError("ZCode 插件源校验失败")
        sync_tree(PLUGIN, self.marketplace)
        archive_merged_score(self.marketplace / "skills", self.root, self.id)
        if diff_tree(tree_state(PLUGIN), self.marketplace):
            raise ValueError("ZCode 市场副本与源码不一致，保留额外文件并暂停安装")
        if listing.get("version") != self.version:
            backup(self.root, self.id, [self.marketplace_json])
            listing["version"] = self.version
            write_json(self.marketplace_json, catalog)
        # 宿主负责安装事务和登记。同版本也要刷新，不能依据版本号跳过。
        result = self.cli("update", self.plugin_id)
        if not result.get("ok") or result.get("pluginId") != self.plugin_id:
            raise RuntimeError("ZCode 未确认更新目标插件")

    def verify(self) -> list[str]:
        expected = tree_state(PLUGIN)
        entry = self.local_entry()
        _, listing = self.catalog()
        cache = self.cache_base / self.version
        problems = diff_tree(expected, self.marketplace) + diff_tree(expected, cache)
        if listing.get("version") != self.version or entry["version"] != self.version:
            problems.append("ZCode 市场或登记版本与 ZCode 清单不符")
        if Path(entry["installPath"]).resolve() != cache.resolve():
            problems.append("ZCode 登记的实际缓存路径不匹配")
        loaded = [p for p in self.cli("list") if p["id"] == self.plugin_id]
        if len(loaded) != 1 or not loaded[0]["enabled"] or Path(loaded[0]["rootPath"]).resolve() != cache.resolve():
            problems.append("ZCode 未从目标缓存启用插件")
        else:
            actual = loaded[0]
            if actual.get("skillCount") != len(SKILLS) or actual.get("diagnostics"):
                problems.append("ZCode 技能数量异常或宿主报告加载问题")
            events = {h["event"] for h in actual.get("hookDetails", []) if h.get("runnable")}
            declared = read_json(PLUGIN / "hooks/hooks.json")["hooks"]
            missing = set(declared) - events
            if missing:
                problems.append("ZCode 未加载可运行的钩子：" + "、".join(sorted(missing)))
        problems += smoke_checks(cache)
        return problems


class Claude:
    id = "claude"
    root = HOME / ".claude/plugins"
    plugin_id = "wenxu-ai@ai-project-steward"

    def __init__(self):
        self.marketplace = self.root / "marketplaces/ai-project-steward/plugins/wenxu-ai"
        self.cache_base = self.root / "cache/ai-project-steward/wenxu-ai"
        self.registry = self.root / "installed_plugins.json"
        self.version = self._installed_version()

    def _installed_version(self) -> str:
        try:
            entry = next(e for e in read_json(self.registry)["plugins"][self.plugin_id] if e["scope"] == "user")
            return entry["version"]
        except (KeyError, StopIteration):
            return "0.2.0"

    def _adapted(self) -> tuple[str, str, str]:
        body = {
            "name": "wenxu-ai",
            "version": self.version,
            "description": read_json(PLUGIN / ".zcode-plugin/plugin.json")["description"],
            "author": {"name": "Wenxu"},
            "keywords": ["documentation", "diagrams", "release-packaging"],
        }
        relpath = ".claude-plugin/plugin.json"
        text = json.dumps(body, ensure_ascii=False, indent=2) + "\n"
        return relpath, text, hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _write_adapted(self, target: Path):
        relpath, text, _ = self._adapted()
        path = target / relpath
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))

    def needs_update(self) -> bool:
        relpath, _, digest = self._adapted()
        return bool(diff_tree(plugin_state({relpath: digest}), self.marketplace))

    def bump_version(self) -> str:
        major, minor, patch = (int(x) for x in self.version.split("."))
        self.version = f"{major}.{minor}.{patch + 1}"
        print(f"  claude version bumped -> {self.version}")
        return self.version

    def sync(self):
        if self.needs_update():
            self.bump_version()
        backup(self.root, self.id, [self.registry])
        sync_tree(PLUGIN, self.marketplace)
        archive_merged_score(self.marketplace / "skills", self.root, self.id)
        self._write_adapted(self.marketplace)
        cache_dir = self.cache_base / self.version
        sync_tree(PLUGIN, cache_dir)
        self._write_adapted(cache_dir)
        reg = read_json(self.registry)
        entries = reg["plugins"][self.plugin_id]
        entry = next(e for e in entries if e["scope"] == "user")
        entry["version"] = self.version
        entry["installPath"] = str(cache_dir)
        entry["lastUpdated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        write_json(self.registry, reg)

    def verify(self) -> list[str]:
        relpath, _, digest = self._adapted()
        expected = plugin_state({relpath: digest})
        problems = diff_tree(expected, self.marketplace) + diff_tree(expected, self.cache_base / self.version)
        try:
            entry = next(e for e in read_json(self.registry)["plugins"][self.plugin_id] if e["scope"] == "user")
            if entry["version"] != self.version:
                problems.append(f"registry version {entry['version']} != {self.version}")
            elif not Path(entry["installPath"]).is_dir():
                problems.append("registry installPath missing")
        except (KeyError, StopIteration):
            problems.append("registry entry missing")
        problems += smoke_checks(self.cache_base / self.version)
        return problems


class Codex:
    """使用宿主 CLI 更新完整插件，避免技能已更新而钩子仍停留在旧缓存。"""

    id = "codex"
    plugin_id = "wenxu-ai@personal"

    def cli(self, *args: str) -> str:
        candidates = ("codex.exe", "codex.cmd", "codex") if os.name == "nt" else ("codex",)
        executable = next((path for name in candidates if (path := shutil.which(name))), None)
        if not executable:
            raise RuntimeError("找不到 Codex CLI，不能确认或更新已安装插件")
        result = subprocess.run(
            [executable, "plugin", *args], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=60,
        )
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or result.stdout.strip() or "Codex CLI 失败")
        return result.stdout

    def installed(self) -> dict:
        manifest = read_json(HOME / ".agents/plugins/marketplace.json")
        if manifest.get("name") != "personal":
            raise ValueError("当前同步目标仅支持已确认的 personal 本地市场")
        listing = json.loads(self.cli("list", "--marketplace", "personal", "--json"))
        entry = next((p for p in listing.get("installed", [])
                      if p.get("pluginId") == self.plugin_id), None)
        if not entry or entry.get("source", {}).get("source") != "local":
            raise ValueError("未找到已安装的本地 wenxu-ai@personal")
        return entry

    def source(self, entry: dict) -> Path:
        target = Path(entry["source"]["path"]).resolve()
        if target.name != "wenxu-ai" or not target.is_dir():
            raise ValueError("插件源路径不符合已安装插件目录约定")
        return target

    def sync(self):
        entry = self.installed()
        target = self.source(entry)
        # 宿主 add 会刷新本地插件缓存；随后 verify 核对真实缓存内容。
        # 不依赖可选技能，也不为了同步文件修改仓库版本或宿主信任记录。
        sync_tree(PLUGIN, target)
        archive_merged_score(target / "skills", HOME / ".codex/plugins", self.id)
        print(self.cli("add", self.plugin_id).strip())

    def verify(self) -> list[str]:
        try:
            entry = self.installed()
            expected = tree_state(PLUGIN)
            problems = diff_tree(expected, self.source(entry))
            if entry.get("enabled") is False:
                problems.append("Codex 插件未启用")
            version = read_json(PLUGIN / ".codex-plugin/plugin.json")["version"]
            if entry.get("version") != version:
                problems.append(f"installed version {entry.get('version')} != {version}")
            cache = HOME / ".codex/plugins/cache/personal/wenxu-ai" / version
            problems += diff_tree(expected, cache)
            problems += smoke_checks(cache)
            return problems
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            return [f"Codex 完整插件校验失败: {exc}"]


class SkillHost:
    def __init__(self, id: str, root: Path):
        self.id, self.root = id, root

    def sync(self):
        self.root.mkdir(parents=True, exist_ok=True)
        for name in SKILLS:
            sync_tree(PLUGIN / "skills" / name, self.root / name)
        archive_merged_score(self.root, self.root.parent, self.id)

    def verify(self) -> list[str]:
        problems = []
        if OLD_SCORE not in SKILLS and os.path.lexists(self.root / OLD_SCORE):
            problems.append(f"旧评分技能仍在扫描目录 {self.root / OLD_SCORE}")
        for name in SKILLS:
            problems += [f"{name}: {p}" for p in diff_tree(tree_state(PLUGIN / "skills" / name), self.root / name)]
        return problems


PRIMARY_HOSTS = ("codex", "zcode")
HOSTS = {
    "zcode": Zcode,
    "claude": Claude,
    "codex": Codex,
    "kimi": lambda: SkillHost("kimi", HOME / ".kimi/skills"),
    "kimi-code": lambda: SkillHost("kimi-code", HOME / ".kimi-code/skills"),
    "opencode": lambda: SkillHost("opencode", Path(os.environ.get("XDG_CONFIG_HOME") or HOME / ".config") / "opencode/skills"),
    "agents": lambda: SkillHost("agents", HOME / ".agents/skills"),
}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true", help="verify only, no writes")
    ap.add_argument("--only", help="逗号分隔的宿主。更新 Codex 或 ZCode 时总是同步两端，--check 可单独诊断")
    args = ap.parse_args()
    selected = list(dict.fromkeys(args.only.split(","))) if args.only else list(PRIMARY_HOSTS)
    if set(selected) - HOSTS.keys(): ap.error("--only 包含未知宿主")
    if not args.check and any(name in PRIMARY_HOSTS for name in selected):
        selected.extend(name for name in PRIMARY_HOSTS if name not in selected)
    failures = 0
    for name in selected:
        mode = "CHECK" if args.check else "SYNC"
        print(f"[{mode}] {name}")
        try:
            # 分别执行并记录结果，任一端失败时仍检查另一端。
            host = HOSTS[name]()
            if not args.check:
                host.sync()
            problems = host.verify()
        except Exception as exc:  # noqa: BLE001 - report any host failure and continue
            problems = [f"{mode.lower()} error: {exc}"]
        if problems:
            failures += 1
            print(f"  FAIL {name}")
            for p in problems[:20]:
                print(f"    - {p}")
            if len(problems) > 20:
                print(f"    ... and {len(problems) - 20} more")
        else:
            print(f"  PASS {name}")
    print("RESULT:", "PASS" if failures == 0 else f"FAIL ({failures} host(s))")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
