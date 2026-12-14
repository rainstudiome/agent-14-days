"""第 4 天练习 2 的参考答案：挑工具说明的毛病，改一版，再用同一个问题对比。

对比同一套工具函数在不同说明下的表现：原版说明 vs 改后说明（加 --all 还会跑一次删空说明的对照，对应正文实验 1）。
运行：uv run day04/tests/compare_descriptions.py
      uv run day04/tests/compare_descriptions.py --all
      uv run day04/tests/compare_descriptions.py "请求体太大时返回什么状态码？"
"""

import copy
import os
import sys
from pathlib import Path

DAY04 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DAY04))

import agent  # noqa: E402
import tools  # noqa: E402

# 改后说明：补齐了三个工具的分工、参数上限、单次搜索词的限制，以及拿到行号后怎么配合 read_file
IMPROVED_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": (
                "列出目录树，子目录以 / 结尾并用空格缩进，自动跳过 .git、__pycache__ 等无关目录，最多列出 200 项。"
                "只在刚接触项目、想了解整体结构，或不确定目录名时使用；"
                "如果已经知道要找什么词（如函数名、配置项、状态码），直接用 search 更快。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "相对于项目根目录的目录路径，如 '.' 或 'tinynotes'；不要传绝对路径或文件路径",
                    },
                    "depth": {"type": "integer", "description": "往下展开几层，取值 1–4，默认 2"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": (
                "按行读取 UTF-8 文本文件，每行格式为「行号| 内容」。单次最多返回 200 行；"
                "没读完时末尾会提示总行数和下一段的 start_line。"
                "配合 search 使用时，把 start_line 设在命中行往前 10–20 行、"
                "max_lines 设成 40–80 行即可，不必从第 1 行通读全文。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "相对于项目根目录的文件路径，如 'docs/api.md'"},
                    "start_line": {"type": "integer", "description": "起始行号（从 1 开始），默认 1"},
                    "max_lines": {"type": "integer", "description": "本次最多读取的行数，取值 1–200，默认 200"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search",
            "description": (
                "在项目文本文件里按字面子串搜索（不区分大小写，不支持正则或空格分词），"
                "返回「文件路径:行号: 内容」，最多 50 处，单行超 200 字会截断。"
                "优先搜代码里可能出现的英文名、数字或短词（如 '422'、'MAX_'、'PORT'），一次只传一个词；"
                "中文词搜不到时换英文标识符再搜。找到行号后再用 read_file 读上下文。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {
                        "type": "string",
                        "description": (
                            "要搜的单个词或连续片段，如 'MAX_NOTE_LENGTH' 或 '422'；不要把多个词用空格拼在一起"
                        ),
                    },
                    "path": {
                        "type": "string",
                        "description": (
                            "限定在某个子目录或单个文件里搜，如 'tinynotes' 或 'docs/api.md'；不填则搜整个项目"
                        ),
                    },
                },
                "required": ["keyword"],
            },
        },
    },
]


def strip_descriptions(tool_defs: list[dict]) -> list[dict]:
    """把工具和参数的 description 全改成空字符串（对应正文第五节实验 1）。"""
    cleaned = copy.deepcopy(tool_defs)
    for item in cleaned:
        item["function"]["description"] = ""
        for prop in item["function"]["parameters"]["properties"].values():
            prop.pop("description", None)
    return cleaned


def run_once(label: str, tool_defs: list[dict], question: str) -> dict:
    print(f"=== {label} ===")
    messages = [{"role": "system", "content": agent.SYSTEM}, {"role": "user", "content": question}]
    first_input = total_input = calls_count = 0
    for step in range(1, agent.MAX_STEPS + 1):
        resp = agent.client.chat.completions.create(model=agent.MODEL, messages=messages, tools=tool_defs)
        msg = resp.choices[0].message
        tokens = resp.usage.prompt_tokens
        if step == 1:
            first_input = tokens
        total_input += tokens
        messages.append(agent.assistant_message(msg))
        if not msg.tool_calls:
            first_line = (msg.content or "").strip().splitlines()[0]
            print(f"[第 {step} 轮] 给出回答：{first_line[:70]}")
            return {
                "label": label,
                "steps": step,
                "tool_calls": calls_count,
                "first_input": first_input,
                "total_input": total_input,
            }
        for call in msg.tool_calls:
            calls_count += 1
            print(f"[第 {step} 轮] {call.function.name}({call.function.arguments})")
            result = tools.call_tool(call.function.name, call.function.arguments)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
    print(f"到了 {agent.MAX_STEPS} 轮还没有最终回答。")
    return {
        "label": label,
        "steps": agent.MAX_STEPS,
        "tool_calls": calls_count,
        "first_input": first_input,
        "total_input": total_input,
    }


if __name__ == "__main__":
    tools.set_root(os.environ.get("REPO") or DAY04.parent / "sample_repo")
    run_all = "--all" in sys.argv
    raw_args = [a for a in sys.argv[1:] if a != "--all"]
    question = " ".join(raw_args) or "笔记太长时，接口返回什么状态码？"
    print(f"问题：{question}\n")

    variants = []
    if run_all:
        variants.append(("空说明（实验 1）", strip_descriptions(tools.TOOLS)))
    variants.append(("原版说明", tools.TOOLS))
    variants.append(("改后说明", IMPROVED_TOOLS))

    stats = []
    for name, defs in variants:
        stats.append(run_once(name, defs, question))
        print()

    print("—— 对比小结 ——")
    for s in stats:
        print(
            f"{s['label']:<14}  请求模型 {s['steps']} 次｜调工具 {s['tool_calls']} 次｜"
            f"第 1 轮输入 {s['first_input']} token｜累计输入 {s['total_input']} token"
        )
