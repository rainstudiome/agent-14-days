"""第 5 天：权限。规则写在代码里，不写在提示词里。

- 只读的工具：直接执行。
- 会改文件的工具：先给你看改动，你同意了才执行。
- 执行命令：命令必须在白名单里；在白名单里的，也要你同意。

权限模式由环境变量 APPROVE 决定（兼容旧写法 ask / yes / no）：
    manual（默认）：手动审批，每次改文件或跑命令都问你
    auto：自动批准文件改动和白名单内的命令
    readonly：只读模式，一切写文件和跑命令直接拒绝（第 7 天跑评测时用）
"""

import difflib
import os
import shlex
from pathlib import Path

import tools

READ_ONLY = {"list_files", "read_file", "search"}
ALLOWED_COMMANDS = [
    ["python", "-m", "unittest"],
    ["python3", "-m", "unittest"],
]
MODE = os.environ.get("APPROVE", "manual")


def command_allowed(command: str) -> bool:
    if any(ch in command for ch in ";&|<>`$\n\r"):
        return False  # 不允许拼接多条命令、重定向和变量替换
    try:
        parts = shlex.split(command)
    except ValueError:
        return False
    for part in parts:
        target = part.split("=", 1)[-1]
        if Path(target).is_absolute() or ".." in Path(target).parts:
            return False  # 不允许借参数跳出项目目录（比如 unittest discover -s ../../某目录）
    return any(parts[: len(p)] == p for p in ALLOWED_COMMANDS)


def colored_diff(path: str, before: str, after: str) -> str:
    lines = difflib.unified_diff(
        before.splitlines(), after.splitlines(), f"{path}（改前）", f"{path}（改后）", lineterm=""
    )
    out = []
    for line in lines:
        if line.startswith("+") and not line.startswith("+++"):
            out.append(f"\033[32m{line}\033[0m")  # 绿色：新增
        elif line.startswith("-") and not line.startswith("---"):
            out.append(f"\033[31m{line}\033[0m")  # 红色：删除
        else:
            out.append(line)
    return "\n".join(out)


def preview(name: str, args: dict) -> str:
    """把模型想做的事展示给人看。改动本身不成立时（比如原文找不到、路径越界），抛 ToolError。"""
    if name == "edit_file":
        _, before, after = tools.plan_edit(args.get("path", ""), args.get("old_text", ""), args.get("new_text", ""))
        return colored_diff(args["path"], before, after)
    if name == "write_file":
        tools.plan_write(args.get("path", ""))
        content = args.get("content", "")
        if not isinstance(content, str):
            raise tools.ToolError("content 必须是字符串。")
        lines = content.splitlines()
        head = "\n".join(lines[:20]) + ("\n……" if len(lines) > 20 else "")
        return f"新建文件 {args.get('path')}（{len(lines)} 行）：\n{head}"
    if name == "run_command":
        return f"执行命令：{args.get('command')}"
    return f"{name}({args})"


def check(name: str, args: dict) -> str | None:
    """检查一次工具调用。返回 None 表示放行；返回一段话表示不放行，这段话会作为工具结果交给模型。"""
    if name in READ_ONLY or name not in tools.FUNCTIONS:
        return None  # 不认识的工具交给 tools.execute 去报错
    if MODE in ("readonly", "no"):
        return "拒绝执行：现在是只读模式，不能修改文件或执行命令。请只根据读到的内容回答。"
    if name == "run_command" and not command_allowed(str(args.get("command", ""))):
        allowed = "、".join(" ".join(p) for p in ALLOWED_COMMANDS)
        return f"拒绝执行：这条命令不在白名单里，或参数超出了项目目录。只允许在项目内运行：{allowed}。"
    try:
        shown = preview(name, args)
    except tools.ToolError as e:
        return f"出错：{e}"  # 改动本身就不成立，不用麻烦人
    if MODE in ("auto", "yes"):
        print(f"\n{shown}\n[自动批准模式，已放行]")
        return None
    print(f"\n{shown}")
    answer = input("允许吗？输入 y 同意；直接回车或输入 n 拒绝；也可以直接写拒绝的理由：").strip()
    if answer.lower() in ("y", "yes"):
        return None
    if answer.lower() in ("", "n", "no"):
        return "用户拒绝了这次操作。不要换个办法做同样的事；不确定怎么做，就停下来问用户。"
    return f"用户拒绝了这次操作，理由是：{answer}"
