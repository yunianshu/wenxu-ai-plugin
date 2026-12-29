"""只复制明确列出的文件，回收前核实目录身份和内容清单。"""
import hashlib
import json
import os
import re
import stat
import tempfile
import time
from pathlib import Path

from ready_batch import path_parts


def file_key(name):
    parts = path_parts(name)
    if (not parts or name.endswith("/") or "\\" in name or "//" in name
            or any(c in name for c in '<>"|\r\n')
            or any(p in (".git", ".ssh", ".aws", ".gnupg", "id_rsa", "id_ed25519")
                   or p.startswith(".env") or p.endswith((".pem", ".pfx", ".key"))
                   or p.split(".")[0] in {"con", "prn", "aux", "nul", *("com%d" % n for n in range(10)),
                                         *("lpt%d" % n for n in range(10))} for p in parts)):
        raise ValueError(f"自动调度只接受明确的项目相对文件，禁止敏感或有歧义的路径 {name!r}")
    return parts


def identity(path, directory=True):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (not kind(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or (not directory and info.st_nlink != 1)):
        raise ValueError("拒绝链接、重解析点和特殊文件")
    return info.st_dev, info.st_ino


def load_inputs(source, names):
    files = {}
    for name in names:
        path = source
        for part in name.split("/")[:-1]:
            path = path / part
            identity(path)
        target = source / name
        identity(target, False)
        files[name] = target.read_bytes()
    return files


def digest(files):
    hashes = {p: hashlib.sha256(b).hexdigest() for p, b in files.items()}
    return hashlib.sha256(json.dumps(hashes, sort_keys=True).encode("utf-8")).hexdigest()


def materialize(folder, files):
    for name, data in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(data)


def file_digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.digest()


def remove_entry(path, key, checksum=None):
    """逐项校验后回收。客户端刚退出时可能暂时未释放句柄，每次重试都重新核实。"""
    directory = checksum is None
    delays = (0, 0.05, 0.2, 0.5, 1.0, 2.0, 3.0, 4.0)
    for delay in delays:
        if delay:
            time.sleep(delay)
        try:
            if identity(path, directory) != key or path.resolve() != path:
                raise ValueError("待回收路径已替换")
            if directory:
                path.rmdir()
            else:
                if file_digest(path) != checksum or identity(path, False) != key:
                    raise ValueError("待回收内容已变化")
                path.unlink()
            return
        except OSError as exc:
            # Windows 的共享冲突可能晚于子进程退出，普通权限错误不做长时间重试。
            busy = getattr(exc, "winerror", None) in (32, 33)
            if delay == delays[-1] or not (busy or isinstance(exc, PermissionError) and delay < 0.2):
                raise


# 仅在本进程为单次调用创建的私有临时目录中识别客户端产物。
NODE_FILES = {"diagnostics.js", "kernel.js", "meriyah.umd.min.js", "package.json",
              "privileged-node-repl-config.js", "privileged-node-repl.js", "realmChecks.js",
              "tracing.js", "trusted-worker.js", "worker-runtime.js"}


def transient_file(relative):
    parts = relative.parts
    if relative.suffix.casefold() in (".tmp", ".temp"):
        return True
    if len(parts) == 1:
        return re.fullmatch(r"tmp[a-z0-9_]{8}|cast-(?:answer\.[\w-]+|(?:prompt|diff)-[\w-]+\.(?:txt|diff)|"
                            r"(?:work|review)\.[\w-]+\.log)", parts[0])
    if len(parts) == 2 and re.fullmatch(r"\.tmp[0-9A-Za-z]{6}", parts[0]):
        return parts[1] in NODE_FILES
    return (len(parts) == 3 and parts[0] == "node-compile-cache"
            and re.fullmatch(r"v[\d.]+-[\w-]+", parts[1]) and re.fullmatch(r"[0-9a-fA-F]{8}", parts[2]))


def bun_runtime(path):
    # Windows 上 OpenCode 启动时由 Bun 解出的本机模块。普通 DLL 和同名文本不在范围内。
    if not re.fullmatch(r"\.bun-\d{1,10}-[0-9a-f]{16}\.(node|dll)", path.name):
        return False
    identity(path, False)
    with path.open("rb") as stream:
        head = stream.read(64)
        if len(head) != 64 or head[:2] != b"MZ":
            return False
        stream.seek(int.from_bytes(head[60:], "little"))
        return stream.read(4) == b"PE\0\0"


class Runtime:
    """隔离成员及验收进程的临时文件。只在获得明确回执后冻结清单。"""

    def __init__(self, view):
        self.area = view.area
        self.area.check()
        self.folder = self.area.scratch / ("tmp-" + view.folder.name)
        self.folder.mkdir(mode=0o700)
        self.key = identity(self.folder)
        self.entries = None

    def check(self):
        self.area.check()
        if identity(self.folder) != self.key:
            raise ValueError("临时目录已更换")

    def check_subdir(self, path, entries):
        self.check()
        if path != self.folder and (identity(path) != entries[path][0] or path.resolve() != path):
            raise ValueError("临时文件父目录已替换")

    def finish(self):
        entries = {}
        try:
            self.check()
            folders = [self.folder]
            while folders:
                current = folders.pop()
                self.check_subdir(current, entries)
                for path in current.iterdir():
                    try:
                        if stat.S_ISDIR(path.lstat().st_mode):
                            entries[path] = (identity(path), None, 0)
                            folders.append(path)
                        elif transient_file(path.relative_to(self.folder)) or (
                                current == self.folder and bun_runtime(path)):
                            key = identity(path, False)
                            entries[path] = (key, file_digest(path), path.stat().st_size)
                    except (ValueError, OSError):
                        # 单项无法核实就不登记，保留该项，其他独立文件仍可回收。
                        continue
        except (ValueError, OSError):
            # 未能完整核实目录时保留，避免误删或影响已完成任务的验收。
            return
        self.entries = entries

    def reclaim(self, totals):
        if self.entries is None:
            return "调用未确认结束或临时目录无法核实"
        self.check()
        reason = ""
        for path in sorted(self.entries, key=lambda p: len(p.parts), reverse=True):
            key, checksum, size = self.entries[path]
            try:
                self.check_subdir(path.parent, self.entries)
                if checksum is None:
                    self.check_subdir(path, self.entries)
                    if any(path.iterdir()):
                        continue
                remove_entry(path, key, checksum)
                if checksum is not None:
                    totals["files"] += 1
                    totals["bytes"] += size
            except (OSError, ValueError):
                reason = "临时条目已变化或仍被占用"
        self.check()
        if any(self.folder.iterdir()):
            return reason or "存在未登记的临时条目"
        remove_entry(self.folder, self.key)
        totals["removed"] += 1
        return ""


class Copy:
    """一次调用独占一个副本。新增的未知项不允许并入成果或递归回收。"""

    def __init__(self, area, files, writable=(), *, candidate=False):
        self.area = area
        self.allowed = set(files) | set(writable)
        self.parents = {p.as_posix() for name in self.allowed for p in Path(name).parents if p != Path(".")}
        if candidate:
            self.folder = area.root / "candidate"
            self.folder.mkdir()
        else:
            self.folder = Path(tempfile.mkdtemp(prefix="job-", dir=area.scratch))
        self.key = identity(self.folder)
        self.receipt = None
        self.runtime = None
        self.initial = digest(files)
        self.protect = ""
        materialize(self.folder, files)

    def environment(self, **overrides):
        if self.runtime is None:
            self.runtime = Runtime(self)
        self.runtime.check()
        folder = str(self.runtime.folder)
        return dict(os.environ, TEMP=folder, TMP=folder, TMPDIR=folder, **overrides)

    def inspect(self):
        self.area.check()
        if identity(self.folder) != self.key:
            raise ValueError("隔离目录已被替换")
        result, entries = {}, {}

        def scan(folder):
            for path in folder.iterdir():
                name = path.relative_to(self.folder).as_posix()
                if name in self.parents:
                    entries[name] = identity(path)
                    scan(path)
                elif name in self.allowed:
                    entries[name] = identity(path, False)
                    result[name] = path.read_bytes()
                else:
                    raise ValueError("出现未声明文件，保留隔离目录")
        scan(self.folder)
        return result, (entries, digest(result))

    def finish(self):
        if self.runtime is not None:
            self.runtime.finish()
        files, self.receipt = self.inspect()
        # 先冻结各文件的摘要，避免部分回收后将后来写入的内容登记成历史副本。
        self.hashes = {name: hashlib.sha256(data).digest() for name, data in files.items()}
        return files

    def reclaim(self):
        # 只接受本次记录过的同一份快照。未知、被修改或占用的内容保持原样。
        if self.receipt is None:
            return False
        _, current = self.inspect()
        if current != self.receipt:
            return False
        entries = self.receipt[0]
        for name in sorted(entries, key=lambda n: n.count("/"), reverse=True):
            target = self.folder / name
            remove_entry(target, entries[name], self.hashes.get(name))
        remove_entry(self.folder, self.key)
        return True


class Area:
    def __init__(self, source, output):
        if not source.is_dir():
            raise ValueError("输入目录无效")
        if output is None:
            # 计划及输入核实后才创建持久结果目录，多个并发调度各自独占一份。
            base = Path.home().resolve()
            for name in (".local", "share", "multi-ai", "runs"):
                base /= name
                if base.is_relative_to(source):
                    raise ValueError("默认结果目录位于输入目录内，请用 --run 指定外部目录")
                base.mkdir(mode=0o700, exist_ok=True)
                identity(base)
                if base.resolve() != base:
                    raise ValueError("默认结果目录不能经过链接")
            root = Path(tempfile.mkdtemp(prefix="run-", dir=base))
        else:
            if output.is_symlink():
                raise ValueError("运行目录不能是链接")
            root = output.resolve()
            if root.is_relative_to(source):
                raise ValueError("运行目录必须位于有效输入目录之外")
            root.mkdir(mode=0o700, exist_ok=False)
        self.source = source
        self.source_key = identity(source)
        self.root = root
        self.scratch = root / "scratch"
        self.scratch.mkdir()
        self.keys = (identity(root), identity(self.scratch))
        self.copies = []
        self.saved = None

    def check(self):
        if self.root.resolve() != self.root or (identity(self.root), identity(self.scratch)) != self.keys:
            raise ValueError("运行目录身份发生变化")

    def copy(self, files, writable=()):
        self.check()
        copy = Copy(self, files, writable)
        self.copies.append(copy)
        return copy

    def save(self, state):
        if self.root.resolve() != self.root or identity(self.root) != self.keys[0]:
            raise ValueError("运行目录已被替换")
        path = self.root / "state.json"
        if self.saved is None:
            if os.path.lexists(path):
                raise ValueError("运行记录已存在")
        elif (identity(path, False), path.read_bytes()) != self.saved:
            raise ValueError("运行记录遭到外部修改")
        data = json.dumps(state, ensure_ascii=False, indent=2).encode("utf-8")
        f = tempfile.NamedTemporaryFile("wb", dir=self.root, delete=False)
        temp = Path(f.name)
        key = identity(temp, False)
        written = False
        try:
            with f:
                f.write(data)
            written = True
            os.replace(temp, path)
        except (OSError, KeyboardInterrupt):
            if os.path.lexists(temp) and identity(self.root) == self.keys[0] and identity(temp, False) == key:
                actual = temp.read_bytes()
                if actual == data or (not written and data.startswith(actual)):
                    remove_entry(temp, key, hashlib.sha256(actual).digest())
            raise
        self.saved = (identity(path, False), data)

    def cleanup(self, *, verified=True):
        reasons = {}
        runtime = {"removed": 0, "files": 0, "bytes": 0}
        removed = 0
        for copy in self.copies:
            if copy.runtime is not None:
                try:
                    reason = copy.runtime.reclaim(runtime)
                except (OSError, ValueError):
                    reason = "临时目录身份异常或仍被占用"
                if reason:
                    reasons[copy.runtime.folder.name] = reason
            name = copy.folder.name
            if copy.protect or copy.receipt is None:
                reasons[name] = copy.protect or "没有完成回执或文件范围异常"
                continue
            if not verified and copy.receipt[1] != copy.initial:
                reasons[name] = "保留未交付的写入"
                continue
            try:
                if copy.reclaim():
                    removed += 1
                    continue
            except OSError as exc:
                code = getattr(exc, "winerror", None) or exc.errno
                reasons[name] = f"系统暂时无法回收副本，错误码 {code}"
                continue
            except ValueError:
                pass
            reasons[name] = "副本已变化或仍被占用"
        try:
            self.check()
            if any(item.name not in reasons for item in self.scratch.iterdir()):
                reasons["scratch"] = "有不属于本轮的条目"
            elif not reasons:
                remove_entry(self.scratch, self.keys[1])
        except (OSError, ValueError):
            reasons["scratch"] = "工作区身份异常或仍被占用"
        return {"removed": removed, "retained": list(reasons), "reasons": reasons, "runtime": runtime}
