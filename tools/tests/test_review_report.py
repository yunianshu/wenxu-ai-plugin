"""复验项目审查生成器实际导出的 XLSX，独立核对计分口径和空白单元格。"""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "wenxu-ai/skills/project-code-review/scripts/render-review.mjs"
LIBRARY = SCRIPT.parents[1] / "references/project-scoring-criteria.md"
IDS = re.findall(r"^\| ([ACSTRE]\d-\d{2}) \|", LIBRARY.read_text(encoding="utf-8"), re.M)
RUNTIME = Path.home() / ".cache/codex-runtimes/codex-primary-runtime/dependencies/node"
MODULES = Path(os.environ.get("CODEX_NODE_MODULES", RUNTIME / "node_modules"))
BUNDLED = RUNTIME / "bin" / ("node.exe" if os.name == "nt" else "node")
NODE = str(BUNDLED) if BUNDLED.is_file() else shutil.which("node")
HAS_LIBRARY = (MODULES / "@oai/artifact-tool").is_dir()


def scope(name="样例"):
    checks = {key.split("-")[0]: dict(target="入口", question="可运行吗", priority="高",
              verify="检查输出", source="样本", evidence="隔离输入", detail="可复算") for key in IDS}
    items = {key: dict(value=5 if key.endswith("-01") else "N/A", detail="校准样本") for key in IDS}
    return dict(name=name, profile="服务端/API", snapshot="隔离", coverage="计分",
                checks=checks, items=items, findings=[], evidence=[])


def read_sheets(file):
    result = {}
    with zipfile.ZipFile(file) as book:
        names = ET.fromstring(book.read("xl/workbook.xml")).findall(".//{*}sheet")
        for index, sheet in enumerate(names, 1):
            data = ET.fromstring(book.read(f"xl/worksheets/sheet{index}.xml"))
            cells = {}
            for cell in data.iterfind(".//{*}c"):
                value = cell.findtext("{*}v")
                if cell.get("t") == "e":
                    raise AssertionError((sheet.get("name"), cell.get("r"), value))
                if cell.get("t") == "n" and value is not None:
                    value = float(value)
                cells[cell.get("r")] = value
            result[sheet.get("name")] = cells
    return result


@unittest.skipUnless(NODE, "需要 Node.js")
class ReviewReportTests(unittest.TestCase):
    def render(self, scopes, phase="final", error=None, script=SCRIPT):
        with tempfile.TemporaryDirectory(prefix="评审报告 ") as directory:
            data, out = Path(directory) / "data.json", Path(directory) / "result.xlsx"
            data.write_text(json.dumps(dict(phase=phase, date="2026-01-01", scopes=scopes)), encoding="utf-8")
            proc = subprocess.run([NODE, str(script), str(data), str(out), str(MODULES)],
                                  capture_output=True, encoding="utf-8", timeout=90)
            if error:
                self.assertNotEqual(proc.returncode, 0)
                self.assertIn(error, proc.stderr)
                self.assertFalse(out.exists())
                return
            self.assertEqual(proc.returncode, 0, proc.stderr[-1000:])
            return read_sheets(out)

    def test_rejects_inconsistent_model_weights(self):
        with tempfile.TemporaryDirectory(prefix="独立审查技能 ") as directory:
            skill = shutil.copytree(SCRIPT.parents[1], Path(directory) / "project-code-review")
            model = skill / "references/scoring-model-v1.md"
            before = model.read_text(encoding="utf-8")
            model.write_text(before.replace("| 20 | 20 | 20 | 15 | 15 | 10 |",
                                            "| 21 | 20 | 20 | 15 | 15 | 10 |", 1), encoding="utf-8")
            self.render([scope()], error="权重有误", script=skill / "scripts" / SCRIPT.name)

    @unittest.skipUnless(HAS_LIBRARY, "需工作区 @oai/artifact-tool，可设置 CODEX_NODE_MODULES")
    def test_standalone_skill_uses_its_own_model_for_workbook(self):
        with tempfile.TemporaryDirectory(prefix="独立审查技能 ") as directory:
            skill = shutil.copytree(SCRIPT.parents[1], Path(directory) / "project-code-review")
            model = skill / "references/scoring-model-v1.md"
            modified = model.read_text(encoding="utf-8").replace("架构边界与依赖方向", "校准用架构项", 1)
            model.write_text(modified.replace("| 20 | 20 | 20 | 15 | 15 | 10 |",
                                              "| 24 | 16 | 20 | 15 | 15 | 10 |", 1), encoding="utf-8")
            example = scope()
            example["items"]["A1-01"]["value"] = 0
            sheets = self.render([example], script=skill / "scripts" / SCRIPT.name)
            self.assertEqual(sheets["维度评分"]["E6"], 24)
            self.assertEqual(sheets["工程明细"]["E6"], "校准用架构项")
            self.assertEqual(sheets["审查结论"]["C8"], "94.0")

    def test_rejects_incomplete_inconsistent_or_invalid_scores(self):
        self.assertEqual(len(set(IDS)), 48)
        cases = [
            ("48 项", lambda s: s["items"].pop("A1-01")),
            ("与子项汇总冲突", lambda s: s["checks"]["A1"].update(value=3)),
            ("满分为 3", lambda s: s["items"]["A1-02"].update(value=2)),
            ("需关联另一条", lambda s: s["items"]["A1-02"].update(value="合并计分", mergedInto="A1-02")),
            ("分值或状态无效", lambda s: s["items"]["A1-01"].update(value=[2, 2])),
            ("分值或状态无效", lambda s: s["items"]["A1-01"].update(value="待评测")),
            ("内部字段", lambda s: s.update(itemRows=[])),
        ]
        for message, change in cases:
            with self.subTest(error=message):
                example = scope()
                change(example)
                self.render([example], error=message)

    @unittest.skipUnless(HAS_LIBRARY, "需工作区 @oai/artifact-tool，可设置 CODEX_NODE_MODULES")
    def test_plan_keeps_unmeasured_cells_empty(self):
        plan = scope()
        for item in plan["items"].values():
            if item["value"] != "N/A": item["value"] = "待评测"
        result = self.render([plan], phase="plan")
        self.assertNotIn("审查结论", result)
        rows = result["检查项库"]
        self.assertEqual([rows[f"C{i}"] for i in range(6, 54)], IDS)
        self.assertTrue(all(rows.get(f"{c}{i}") is None for i in range(6, 54) for c in "GHI"))
        self.assertEqual(rows["F6"], 5)
        self.assertIsNone(rows.get("F7"))

    @unittest.skipUnless(HAS_LIBRARY, "需工作区 @oai/artifact-tool，可设置 CODEX_NODE_MODULES")
    def test_scores_ranges_red_lines_and_isolated_scopes(self):
        a, b, c = scope("补证"), scope("阻断"), scope("区间")
        a["items"]["A1-01"]["value"] = 0
        a["items"]["A1-02"]["value"] = "U"
        a["items"]["A2-02"].update(value="合并计分", mergedInto="A2-01")
        a["summary"] = dict(strengths="已核对", priority="优先验证", risks="普通证据缺口")
        b["findings"] = [dict(id="F1", item="C1", severity="P1", title="阻断", where="入口",
                              evidence="隔离", condition="条件", impact="影响", fix="修复", retest="复验")]
        rows = (12, 13, 14, 15, 17, 18, 19, 21, 22, 24, 25, 26, 27, 29, 30, 31, 33, 34, 35, 36)
        b["original"] = {str(i): dict(value=0 if i == 33 else 5, evidence="样例", detail="红线") for i in rows}
        c["items"]["A1-01"]["value"] = [1, 4]
        c["evidence"] = [dict(kind="关键待补证", id="U1", subject="关键能力", result="待核对",
                              source="样本", next="实测")]
        result = self.render([a, b, c])
        items, details, top = (result[name] for name in ("检查项库", "工程明细", "审查结论"))
        self.assertEqual([items[k] for k in ("F6", "G6", "E7", "F7")], [3, 0, "待补证", 2])
        self.assertTrue(all(items.get(k) is None for k in ("G7", "H7", "I7", "F9", "G9")))
        self.assertEqual([details[k] for k in ("F6", "G6", "H6", "M6", "N6")], ["区间", 0, 2, 5, 0])
        self.assertEqual([top[k] for k in ("C8", "F8", "D9", "E9", "C10", "D10")],
                         ["95.0–97.0", 0.95, "存在阻断风险", "不合格", "96.0–99.0", "待补证"])
        self.assertIn("已核对", top.values())
        self.assertEqual(items["C149"], IDS[-1])

    @unittest.skipUnless(HAS_LIBRARY, "需工作区 @oai/artifact-tool，可设置 CODEX_NODE_MODULES")
    def test_legacy_summary_does_not_invent_item_scores(self):
        example = scope()
        del example["items"]
        for check in example["checks"].values(): check["value"] = "N/A"
        result = self.render([example])
        self.assertNotIn("检查项库", result)
        self.assertEqual(result["审查结论"]["D8"], "无适用项")


if __name__ == "__main__":
    unittest.main()
