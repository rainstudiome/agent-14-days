"""第 4 天：换上重新设计的工具（tools.py）。循环和第 3 天一样。

运行：uv run day04/agent.py "笔记太长时，接口返回什么状态码？"
换成你自己的项目：REPO=/你的项目路径 uv run day04/agent.py "问题"
"""

import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

import tools

load_dotenv()
client = OpenAI(base_url=os.environ["BASE_URL"], api_key=os.environ["API_KEY"])
MODEL = os.environ["MODEL"]
MAX_STEPS = 15

SYSTEM = """你是代码仓库助手，回答用户关于这个项目的问题。
- 先用工具查，再回答。没看过的内容不要猜。
- 不知道东西在哪，先用 search 按关键词找，或者用 list_files 看目录。
- 文件很长时，read_file 只返回一段；需要的话接着往后读。
- 回答时说明依据：在哪个文件、第几行。
- 项目里找不到答案，就直接说找不到。"""


def assistant_message(msg) -> dict:
    """把模型这一轮的回复记进对话。"""
    m = {"role": "assistant", "content": msg.content or ""}
    if msg.tool_calls:
        m["tool_calls"] = [
            {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
            for c in msg.tool_calls
        ]
    if getattr(msg, "reasoning_content", None):  # 有些思考模型要求把思考内容原样带回去
        m["reasoning_content"] = msg.reasoning_content
    return m


def run(question: str) -> str:
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
    for step in range(1, MAX_STEPS + 1):
        resp = client.chat.completions.create(model=MODEL, messages=messages, tools=tools.TOOLS)
        msg = resp.choices[0].message
        messages.append(assistant_message(msg))
        if not msg.tool_calls:
            return msg.content
        for call in msg.tool_calls:
            print(f"[第 {step} 轮] {call.function.name}({call.function.arguments})")
            result = tools.call_tool(call.function.name, call.function.arguments)
            messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
    return f"到了 {MAX_STEPS} 轮还没有最终回答，停止。"


if __name__ == "__main__":
    tools.set_root(os.environ.get("REPO") or Path(__file__).resolve().parent.parent / "sample_repo")
    print(run(" ".join(sys.argv[1:]) or input("问题：")))
