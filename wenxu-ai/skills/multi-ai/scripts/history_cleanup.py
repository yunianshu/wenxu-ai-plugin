"""按项目登记可重试的残留。只从协调者的独立记录取证，不扫描系统临时目录。"""
import hashlib
import json
import os
import re
import stat
import tempfile
from pathlib import Path

from ready_batch import unique_fields
from staging import file_digest, identity, remove_entry


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def fingerprint(data):
    return hashlib.sha256(data).hexdigest()


def require(condition, message="原有清单或目录身份不匹配"):
    if not condition:
        raise ValueError(message)


def store_dir(area, create):
    """不同插件安装副本共享同一用户的记录，隔离不同输入根和重建后的同名项目。"""
    require(identity(area.source) == area.source_key and area.source.resolve() == area.source)
    scope = fingerprint(encode([os.path.normcase(str(area.source)), area.source_key]))
    base = Path.home().resolve()
    for name in (".config", "multi-ai", "cleanup", scope):
        base /= name
        if create:
            base.mkdir(mode=0o700, exist_ok=True)
        if not os.path.lexists(base):
            return None
        identity(base)
        require(base.resolve() == base)
    return base


def stamp(key, checksum):
    return [*key, None if checksum is None else checksum.hex()]


def deferred(area, state):
    """只从结束前的内存快照登记，不能让陌生、未完成或未交付的文件获得删除资格。"""
    retained = set(state["cleanup"]["retained"])
    if not retained:
        return None
    groups = {}
    for view in area.copies:
        runtime = view.runtime
        if runtime and runtime.folder.name in retained and runtime.entries is not None:
            entries = {fingerprint(path.relative_to(runtime.folder).as_posix().encode()): stamp(key, checksum)
                       for path, (key, checksum, _) in runtime.entries.items()}
            groups[runtime.folder.name] = [runtime.key, entries]
        if view.folder.name not in retained or view.protect or view.receipt is None:
            continue
        if state["status"] != "verified" and view.receipt[1] != view.initial:
            continue
        entries = {fingerprint(name.encode()): stamp(key, view.hashes.get(name))
                   for name, key in view.receipt[0].items()}
        groups[view.folder.name] = [view.key, entries]
    area.check()
    if not groups and not ("scratch" in retained and not any(area.scratch.iterdir())):
        return None
    return {"version": 1, "root": str(area.root), "keys": area.keys, "groups": groups}


def publish(folder, area, manifest):
    """终态落盘后才发布，运行中的目录不会被其他协调者接管。"""
    data = encode({"project": folder.name, "manifest": manifest,
                   "state_key": area.saved[0], "state_hash": fingerprint(area.saved[1])})
    target = folder / (fingerprint(data) + ".json")
    with tempfile.NamedTemporaryFile("wb", delete=False, dir=folder) as f:
        temp = Path(f.name)
        f.write(data)
    try:
        require(not os.path.lexists(target))
        os.replace(temp, target)
    finally:
        if os.path.lexists(temp):
            remove_entry(temp, identity(temp, False), hashlib.sha256(data).digest())


def lock_record(stream):
    """同一记录只允许一名清理者处理。进程退出或文件关闭时系统解除锁。"""
    if os.name == "nt":
        import msvcrt
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)


def check_idle(path):
    """历史回收增加占用检查，Windows 还核对额外数据流。"""
    if os.name != "nt":
        import fcntl
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | os.O_NONBLOCK)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(fd)
        return
    import ctypes as ct
    from ctypes import wintypes as w

    class Stream(ct.Structure):
        _fields_ = [("size", ct.c_longlong), ("name", w.WCHAR * 296)]

    kernel = ct.WinDLL("kernel32", use_last_error=True)
    first = kernel.FindFirstStreamW
    first.argtypes = [w.LPCWSTR, ct.c_int, ct.POINTER(Stream), w.DWORD]
    first.restype = w.HANDLE
    more = kernel.FindNextStreamW
    more.argtypes = [w.HANDLE, ct.POINTER(Stream)]
    kernel.FindClose.argtypes = kernel.CloseHandle.argtypes = [w.HANDLE]
    info = Stream()
    bad = w.HANDLE(-1).value
    handle = first(str(path), 0, ct.byref(info), 0)
    if handle == bad:
        require(ct.get_last_error() == 38, "无法核实数据流")
    else:
        try:
            require(info.name == "::$DATA" and not more(handle, ct.byref(info))
                    and ct.get_last_error() == 38, "存在额外数据流")
        finally:
            kernel.FindClose(handle)
    open_handle = kernel.CreateFileW
    open_handle.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE]
    open_handle.restype = w.HANDLE
    # 只读、不共享、打开已有条目、不跟随重解析点。
    handle = open_handle(str(path), 0x80000000, 0, None, 3, 0x02200000, None)
    if handle == bad:
        raise PermissionError("条目正在使用或无法读取")
    kernel.CloseHandle(handle)


def check_dir(path, key):
    require(identity(path) == tuple(key) and path.resolve(strict=True) == path)


def inventory(folder, expected=None):
    """从本地实际目录枚举，不把记录、计划或压缩包中的相对路径拼成删除目标。"""
    files, result, stack = {}, [], [folder]
    while stack:
        parent = stack.pop()
        for entry in parent.iterdir():
            is_dir = stat.S_ISDIR(entry.lstat().st_mode)
            key = identity(entry, is_dir)
            require(entry.resolve(strict=True) == entry)
            rel = entry.relative_to(folder).as_posix()
            if expected is not None:
                saved = expected.get(fingerprint(rel.encode()))
                require(saved and saved[:2] == list(key), "有陌生条目或身份已变更")
                check_idle(entry)
            if is_dir:
                checksum = None
                stack.append(entry)
            else:
                checksum = file_digest(entry)
                files[rel] = checksum.hex()
            if expected is not None:
                require(stamp(key, checksum) == saved, "文件内容已变更")
                result.append((entry, key, checksum))
    if expected is None:
        return fingerprint(json.dumps(files, sort_keys=True).encode())
    return result


def present(path):
    try:
        path.lstat()
        return True
    except FileNotFoundError:
        return False


def reclaim_group(root, keys, retained, name, key, expected, totals):
    root_key, scratch_key = keys
    scratch = root / "scratch"
    check_dir(root, root_key)
    check_dir(scratch, scratch_key)
    require(re.fullmatch(r"(?:tmp-)?job-[a-z0-9_]{8}", name)
            and name in retained)
    group = scratch / name
    if not present(group):
        return
    check_dir(group, key)
    check_idle(group)
    entries = inventory(group, expected)
    # 完整核实一组后从叶子开始删除。中途有变化时，下轮只核实仍存在的原始条目。
    for path, item_key, checksum in reversed(entries):
        check_dir(root, root_key)
        check_dir(scratch, scratch_key)
        check_dir(group, key)
        if path.parent != group:
            parent = path.parent.relative_to(group).as_posix()
            check_dir(path.parent, expected[fingerprint(parent.encode())][:2])
        check_idle(path)
        size = path.lstat().st_size if checksum is not None else 0
        remove_entry(path, item_key, checksum)
        totals["files" if checksum is not None else "directories"] += 1
        totals["bytes"] += size
    check_idle(group)
    remove_entry(group, tuple(key))
    totals["directories"] += 1


def reclaim(area, record, totals):
    require(record["project"] == store_dir(area, False).name)
    manifest = record["manifest"]
    require(manifest["version"] == 1)
    root = Path(manifest["root"])
    require(root.is_absolute() and root != area.root and not area.root.is_relative_to(root)
            and not root.is_relative_to(area.root) and not root.is_relative_to(area.source)
            and not area.source.is_relative_to(root))
    if not present(root):
        # 整个旧运行已经移除，只需注销清单。
        return
    root_key, scratch_key = manifest["keys"]
    check_dir(root, root_key)
    scratch = root / "scratch"
    if not present(scratch):
        return
    check_dir(scratch, scratch_key)
    state_path = root / "state.json"
    require(identity(state_path, False) == tuple(record["state_key"]))
    raw = state_path.read_bytes()
    require(fingerprint(raw) == record["state_hash"], "历史运行记录已变化")
    state = json.loads(raw, object_pairs_hook=unique_fields)
    require(state["status"] in ("verified", "blocked")
            and state["cleanup"]["retry_id"] == fingerprint(encode(manifest)))
    if state["status"] == "verified":
        candidate = root / "candidate"
        identity(candidate)
        require(candidate.resolve() == candidate and inventory(candidate) == state["digest"],
                "已交付候选无法核实")
    check_idle(scratch)
    failure = None
    for name, (key, expected) in manifest["groups"].items():
        try:
            reclaim_group(root, manifest["keys"], state["cleanup"]["retained"], name, key, expected, totals)
        except (ValueError, OSError) as exc:
            # 一组被占用或已改动不妨碍其他独立副本收尾。
            failure = failure or exc
    if failure:
        raise failure
    check_dir(scratch, scratch_key)
    if not any(scratch.iterdir()):
        check_idle(scratch)
        remove_entry(scratch, tuple(scratch_key))
        totals["directories"] += 1


def sweep(area, totals):
    folder = store_dir(area, False)
    if folder is None:
        return
    for ticket in sorted(folder.iterdir()):
        if not re.fullmatch(r"[0-9a-f]{64}\.json", ticket.name):
            continue
        totals["checked"] += 1
        try:
            key = identity(ticket, False)
            with ticket.open("r+b") as stream:
                lock_record(stream)
                raw = stream.read()
                require(fingerprint(raw) == ticket.stem and identity(ticket, False) == key)
                reclaim(area, json.loads(raw, object_pairs_hook=unique_fields), totals)
            remove_entry(ticket, key, hashlib.sha256(raw).digest())
            totals["cleared"] += 1
        except (ValueError, OSError, TypeError, KeyError, IndexError, RuntimeError, AttributeError, OverflowError) as exc:
            reason = "条目被占用或无法访问" if isinstance(exc, OSError) else "清单、身份或内容无法核实"
            totals["retained"][ticket.stem[:16]] = reason


def finalize(area, state):
    """先处理历史，再登记本轮，清理失败不能冒充验收失败或吞掉警告。"""
    report = {"checked": 0, "cleared": 0, "files": 0, "directories": 0, "bytes": 0, "retained": {}}
    cleanup = state["cleanup"]
    cleanup["history"] = report
    try:
        sweep(area, report)
    except (OSError, ValueError, RuntimeError):
        report["warning"] = "无法访问历史回收记录，未扩大扫描范围"
    manifest = None
    try:
        pending = deferred(area, state)
        if pending is not None:
            folder = store_dir(area, True)
            cleanup["retry_id"] = fingerprint(encode(pending))
            manifest = pending
    except (OSError, ValueError, RuntimeError):
        report["warning"] = "本轮残留未能登记，保留原目录"
    area.save(state)
    if manifest is not None:
        try:
            publish(folder, area, manifest)
        except (OSError, ValueError, RuntimeError):
            cleanup.pop("retry_id", None)
            report["warning"] = "本轮残留未能登记，保留原目录"
            area.save(state)
