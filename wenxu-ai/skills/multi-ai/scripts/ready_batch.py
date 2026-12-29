#!/usr/bin/env python3
"""默认无人值守执行已核实的计划，使用 --preview 只读预览批次。"""
import argparse
import json
import sys
from pathlib import Path

STATES = {"pending", "running", "reviewing", "ready_to_merge", "integrated",
          "failed", "blocked", "uncertain"}
ACTIVE = {"running", "reviewing", "ready_to_merge", "uncertain"}


def unique_fields(pairs):
    # JSON 默认保留同名字段的最后一个值，可能丢失正在占用的路径或资源。
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"JSON 字段重复 {key!r}")
        obj[key] = value
    return obj


def string_list(obj, key):
    value = obj.get(key)
    if not isinstance(value, list) or any(not isinstance(v, str) or not v.strip()
                                         or v != v.strip() for v in value):
        raise ValueError(f"任务 {obj.get('id')} 的 {key} 必须是非空字符串组成的数组，元素首尾不得有空白")
    if len(set(value)) != len(value):
        raise ValueError(f"任务 {obj.get('id')} 的 {key} 有重复项")
    return value


def path_parts(value):
    value = value.replace("\\", "/")
    if value == ".":
        return ()
    if value.startswith("/") or any(c in value for c in ":*?[]\x00"):
        raise ValueError(f"不支持此路径 {value!r}")
    parts = value.rstrip("/").split("/")
    if any(p in ("", ".", "..") or p != p.rstrip(" .") for p in parts):
        raise ValueError(f"路径越界或含义不明 {value!r}")
    return tuple(p.casefold() for p in parts)


def overlap(a, b):
    return a[:min(len(a), len(b))] == b[:min(len(a), len(b))]


def conflict(a, b):
    if a["resources"] & b["resources"]:
        return True
    return (any(overlap(p, q) for p in a["write"] for q in b["read"] + b["write"])
            or any(overlap(p, q) for p in a["read"] for q in b["write"]))


def recommend(plan, limit):
    if not isinstance(plan, dict) or not isinstance(plan.get("tasks"), list):
        raise ValueError("计划必须是含 tasks 数组的对象")
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError("--limit 必须是正整数")
    tasks = {}
    for raw in plan["tasks"]:
        if not isinstance(raw, dict):
            raise ValueError("每项任务必须是对象")
        tid, state = raw.get("id"), raw.get("status")
        if not isinstance(tid, str) or not tid.strip() or tid != tid.strip() or tid in tasks:
            raise ValueError(f"任务 ID 无效或重复 {tid!r}")
        if not isinstance(state, str) or state not in STATES:
            raise ValueError(f"任务 {tid} 的状态未知 {state!r}")
        tasks[tid] = {
            "state": state, "deps": string_list(raw, "depends_on"),
            "read": [path_parts(p) for p in string_list(raw, "read_paths")],
            "write": [path_parts(p) for p in string_list(raw, "write_paths")],
            "resources": {r.casefold() for r in string_list(raw, "exclusive_resources")},
        }
    for tid, task in tasks.items():
        for dep in task["deps"]:
            if dep not in tasks:
                raise ValueError(f"任务 {tid} 依赖的任务 {dep} 不存在")
    # 对整个依赖图检查环路，包含已集成任务。
    remaining = {tid: set(t["deps"]) for tid, t in tasks.items()}
    while remaining:
        zeros = {tid for tid, deps in remaining.items() if not deps}
        if not zeros:
            raise ValueError("依赖环导致以下任务无法排序 " + "、".join(sorted(remaining)))
        remaining = {tid: deps - zeros for tid, deps in remaining.items() if tid not in zeros}
    active = [tid for tid, t in tasks.items() if t["state"] in ACTIVE]
    for i, tid in enumerate(active):
        for other in active[:i]:
            if conflict(tasks[tid], tasks[other]):
                raise ValueError(f"任务 {other} 和 {tid} 存在占用冲突，请先核对资源归属")
    # 启动或集成记录与依赖状态矛盾时，不能继续推荐。
    for tid, task in tasks.items():
        if task["state"] in ACTIVE | {"integrated"} and any(
            tasks[d]["state"] != "integrated" for d in task["deps"]
        ):
            raise ValueError(f"任务 {tid} 已启动或集成，但依赖尚未集成")
    selected, waiting = [], {}
    for tid, task in tasks.items():
        if task["state"] != "pending":
            continue
        unmet = [d for d in task["deps"] if tasks[d]["state"] != "integrated"]
        if unmet:
            waiting[tid] = {"depends_on": unmet}
            continue
        conflicts = [other for other in active + selected if conflict(task, tasks[other])]
        if conflicts:
            waiting[tid] = {"conflicts_with": conflicts}
        elif len(active) + len(selected) >= limit:
            waiting[tid] = {"capacity": limit}
        else:
            selected.append(tid)
    return {"recommended_batch": selected, "active": active, "waiting": waiting,
            "blocked_or_failed": [tid for tid, t in tasks.items()
                                  if t["state"] in {"blocked", "failed", "uncertain"}],
            "advisory_only": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("plan", type=Path, help="计划文件，使用 - 从标准输入读取一次性计划")
    parser.add_argument("--limit", type=int, default=3)
    parser.add_argument("--root", type=Path, help="已授权的输入目录，默认使用计划所在目录，标准输入时使用当前目录")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preview", action="store_true", help="只读推荐批次，不派发、不写入、不清理")
    mode.add_argument("--run", type=Path, metavar="DIR", help="指定全新结果目录，省略时在 ~/.local/share/multi-ai/runs 下自动创建")
    args = parser.parse_args()
    try:
        piped = args.plan == Path("-")
        raw = sys.stdin.buffer.read() if piped else args.plan.read_bytes()
        plan = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_fields)
        result = recommend(plan, args.limit)
        if not args.preview:
            sys.dont_write_bytecode = True
            from scheduler import Scheduler
            source = args.root or (Path.cwd() if piped else args.plan.resolve().parent)
            scheduler = Scheduler(plan, args.limit, source, args.run)
            result = scheduler.run()
    except (ValueError, OSError) as exc:
        print(f"计划无效，{exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if args.preview or result["status"] == "verified" else 1


if __name__ == "__main__":
    sys.exit(main())
