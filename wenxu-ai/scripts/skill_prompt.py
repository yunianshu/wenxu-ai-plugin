"""根据本轮明确指令提示适用技能，不访问项目或保存输入。"""
import json
from pathlib import Path
import re
import runpy
import sys
import unicodedata


REVIEW = re.compile(
    r"^(?:请|麻烦)?(?:帮我)?从项目管理(?:的)?(?:各个|各|多个|不同|所有)?"
    r"(?:角度|维度|方面|视角)(?:出发|来看)?[,、:]?(?:请)?(?:帮我)?"
    r"(?:审查|审视|检查|评审|复核)(?:一下)?(?:当前|这个|本|现有)(?:软件)?项目"
    r"(?=$|[,.。!、:;]|哪些|有哪|还存|存在哪|哪里|做得|没做|的(?:交付|管理|需求|范围|进度|资源|质量|成本|风险|验收|问题|不足))"
)
OPT_OUT = re.compile(
    r"(?:不要|不用|无需|禁止|别|不必|不)(?:自动)?(?:调用|使用|触发|加载)?"
    r"(?:任何|这个|该)?(?:技能|插件|wenxu-ai|project-code-review)"
    r"|(?:只|仅)(?:解释|翻译|改写)(?:这句|以上|上述|原句|原话)",
    re.I,
)


def route(event):
    if not isinstance(event, dict) or event.get("hook_event_name") != "UserPromptSubmit":
        return None
    prompt = event.get("prompt")
    if not isinstance(prompt, str):
        return None
    text = "".join(unicodedata.normalize("NFKC", prompt).split())
    if REVIEW.match(text) and not OPT_OUT.search(text):
        return {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": (
                "本轮是软件项目管理审查。请先使用已安装的 wenxu-ai:project-code-review 技能，"
                "读取该技能的 SKILL.md 和 references/project-management.md，再核对项目证据。"
                "区分实现、复验与业务签收，不默认打分。"
                "计划模式下只读，仅要求审查时也保持只读。整改和经验记录均遵守用户要求与当前权限。"
            ),
        }
    # 同一个入口兼容已安装的打包规则，仍由原规则自行判断完整指令及权限。
    packager = Path(__file__).with_name("packager_prompt.py")
    if text.startswith("优化当前项目的打包部署脚本") and packager.is_file():
        return runpy.run_path(str(packager))["route"](event)
    return None


if __name__ == "__main__":
    result = {"continue": True}
    try:
        context = route(json.loads(sys.stdin.buffer.read(1024 * 1024)))
        if context:
            result["hookSpecificOutput"] = context
    except (ValueError, OSError, RecursionError):
        pass
    print(json.dumps(result))
