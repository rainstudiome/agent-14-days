"""第 4 天练习 3 的参考答案：用 MCP 客户端连上 mcp_server.py，问一个关于 sample_repo 的问题。

除了把 mcp_server.py 配进 DeepSeek Harness、Claude Code、Cursor 等现成客户端，
也可以用 MCP Python SDK 写一个最小客户端：通过 stdio 启动 mcp_server.py，动态发现工具，再交给模型调用。
注意看：这个文件完全没有 import tools，所有工具都是通过 MCP 协议拿到的。
运行：uv run day04/tests/mcp_client.py
      uv run day04/tests/mcp_client.py "数据存在哪里？默认文件名是什么？"
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from mcp import Client, StdioServerParameters
from openai import OpenAI

load_dotenv()
DAY04 = Path(__file__).resolve().parent.parent
REPO = Path(os.environ.get("REPO") or DAY04.parent / "sample_repo").resolve()
MAX_STEPS = 10

SYSTEM = """你是代码仓库助手，回答用户关于这个项目的问题。
- 先用工具查，再回答。没看过的内容不要猜。
- 回答时说明依据：在哪个文件、第几行。"""


def assistant_message(msg) -> dict:
    m = {"role": "assistant", "content": msg.content or ""}
    if msg.tool_calls:
        m["tool_calls"] = [
            {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
            for c in msg.tool_calls
        ]
    if getattr(msg, "reasoning_content", None):
        m["reasoning_content"] = msg.reasoning_content
    return m


async def main(question: str) -> None:
    llm = OpenAI(base_url=os.environ["BASE_URL"], api_key=os.environ["API_KEY"])
    model = os.environ["MODEL"]

    # 和 DeepSeek Harness / Claude Code 一样：在后台启动 mcp_server.py，通过 stdio 通信
    server = StdioServerParameters(command=sys.executable, args=[str(DAY04 / "mcp_server.py"), str(REPO)])
    async with Client(server) as mcp_client:
        listed = await mcp_client.list_tools()
        print("通过 MCP 发现的工具：", "、".join(t.name for t in listed.tools))
        openai_tools = [
            {
                "type": "function",
                "function": {"name": t.name, "description": t.description or "", "parameters": t.input_schema},
            }
            for t in listed.tools
        ]

        messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
        for step in range(1, MAX_STEPS + 1):
            resp = llm.chat.completions.create(model=model, messages=messages, tools=openai_tools)
            msg = resp.choices[0].message
            messages.append(assistant_message(msg))
            if not msg.tool_calls:
                print(f"\n{msg.content}")
                return
            for call in msg.tool_calls:
                print(f"[第 {step} 轮] MCP 调用 {call.function.name}({call.function.arguments})")
                try:
                    args = json.loads(call.function.arguments or "{}")
                    res = await mcp_client.call_tool(call.function.name, args)
                    text = "\n".join(block.text for block in res.content if hasattr(block, "text"))
                    result = f"出错：{text}" if res.is_error else text
                except Exception as e:
                    result = f"出错：{e}"
                messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
        print(f"到了 {MAX_STEPS} 轮还没有最终回答，停止。")


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "默认端口和数据库文件名分别是什么？给出文件和行号。"
    print(f"问题：{q}")
    asyncio.run(main(q))
