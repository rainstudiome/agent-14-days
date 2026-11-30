"""第 3 天练习 2 的参考答案：问一个要读很多文件的问题，看它从第几轮开始乱。

在 day03/agent.py 的基础上，每次调用工具时检查三件事，有问题就当场标出来：
重复调用（同一个工具、同样的参数又来一次）、文件被截断、读的文件不存在。
结束时打印一份小结：用了几轮、读了哪些文件、出了哪些问题。
运行：uv run day03/tests/watch_steps.py
      uv run day03/tests/watch_steps.py "你自己的问题"
"""

import json
import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
client = OpenAI(base_url=os.environ["BASE_URL"], api_key=os.environ["API_KEY"])
MODEL = os.environ["MODEL"]
ROOT = Path(os.environ.get("REPO") or Path(__file__).resolve().parent.parent.parent / "sample_repo").resolve()
MAX_STEPS = 10  # 停止条件：最多 10 轮，防止死循环


def resolve(rel: str) -> Path:
    """工具能碰到的范围由代码限定，不靠提示词：只允许访问 ROOT 以内。"""
    path = (ROOT / rel).resolve()
    if not path.is_relative_to(ROOT):
        raise ValueError("只能访问项目目录以内的路径")
    return path


def list_files(path: str = ".") -> str:
    entries = sorted(resolve(path).iterdir())
    return "\n".join(p.name + ("/" if p.is_dir() else "") for p in entries)


def read_file(path: str) -> str:
    return resolve(path).read_text(encoding="utf-8")[:4000]  # 只取前 4000 个字符，控制上下文长度


FUNCTIONS = {"list_files": list_files, "read_file": read_file}
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "列出目录里的文件和子目录，子目录以 / 结尾。路径相对于项目根目录。",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "相对路径，不填就是根目录"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "读取一个文本文件，最多返回前 4000 个字符。",
            "parameters": {
                "type": "object",
                "properties": {"path": {"type": "string", "description": "文件的相对路径"}},
                "required": ["path"],
            },
        },
    },
]


def assistant_message(msg) -> dict:  # 把模型这一轮的回复记进对话，下一轮它才知道自己做过什么
    m = {"role": "assistant", "content": msg.content or ""}
    if msg.tool_calls:
        m["tool_calls"] = [
            {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
            for c in msg.tool_calls
        ]
    if getattr(msg, "reasoning_content", None):  # 有些思考模型要求把思考内容原样带回去
        m["reasoning_content"] = msg.reasoning_content
    return m


DEFAULT_QUESTION = "把 docs/ 下的每一篇文档都和代码对一遍，列出文档里写错的地方，每一处都要说明依据哪个文件的哪一行。"
question = " ".join(sys.argv[1:]) or DEFAULT_QUESTION
print(f"问题：{question}\n")
messages = [
    {"role": "system", "content": "你是代码仓库助手。先用工具查看文件，再回答；没看过的内容不要猜。"},
    {"role": "user", "content": question},
]
seen = {}  # (工具名, 参数) → 第一次出现在第几轮
problems = []  # 记下每一处可疑的地方，最后汇总
for step in range(1, MAX_STEPS + 1):
    resp = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS)
    msg = resp.choices[0].message
    messages.append(assistant_message(msg))
    if not msg.tool_calls:  # 模型不再要工具，说明这就是最终回答
        print(msg.content)
        break
    for call in msg.tool_calls:  # 由程序执行工具，结果作为 tool 消息交还给模型
        print(f"[第 {step} 轮] {call.function.name}({call.function.arguments})")
        notes = []
        try:
            if call.function.name not in FUNCTIONS:
                raise ValueError(f"没有名为 {call.function.name} 的工具")
            args = json.loads(call.function.arguments or "{}")
            key = (call.function.name, json.dumps(args, sort_keys=True, ensure_ascii=False))
            if key in seen:
                notes.append(f"重复：第 {seen[key]} 轮已经调用过一模一样的")
            seen.setdefault(key, step)
            result = FUNCTIONS[call.function.name](**args)
            if call.function.name == "read_file":
                size = len(resolve(args["path"]).read_text(encoding="utf-8"))
                if size > 4000:
                    notes.append(f"截断：文件有 {size} 个字符，只给了前 4000 个，模型不知道后面还有")
        except Exception as e:  # 出错也交还给模型：它看到错误，会自己换个做法
            result = f"出错：{e}"
            notes.append(f"出错：{e}")
        for note in notes:
            print(f"         ⚠ {note}")
            problems.append(f"第 {step} 轮 {call.function.name}({call.function.arguments})：{note}")
        messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
else:
    print(f"到了 {MAX_STEPS} 轮还没有最终回答，停止。")
    problems.append(f"用完了 {MAX_STEPS} 轮，没有给出最终回答")

read = [json.loads(k[1]).get("path") for k in seen if k[0] == "read_file"]
print("\n—— 小结 ——")
print(f"用了 {step} 轮，调用工具 {sum(len(m.get('tool_calls', [])) for m in messages)} 次")
print(f"读过的文件（{len(read)} 个）：{', '.join(read) or '无'}")
print("可疑的地方：" + ("无" if not problems else ""))
for p in problems:
    print(f"  - {p}")
