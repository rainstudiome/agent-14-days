"""第 5 天的工具：在第 4 天的基础上，加了三个会动手的工具。

- edit_file：把文件里的一段原文换成新内容。原文必须在文件里只出现一次。
- write_file：新建文件。已经存在的文件不能用它覆盖，只能用 edit_file 改。
- run_command：执行命令。能不能执行由 permissions.py 决定，这里只管执行。
"""

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(".").resolve()
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", ".idea", ".vscode"}
MAX_LINES = 200  # read_file 一次最多返回多少行
MAX_HITS = 50  # search 最多返回多少处
MAX_ENTRIES = 200  # list_files 最多列出多少项
LINE_PREFIX = re.compile(r"^ *\d+\| ?")


class ToolError(Exception):
    """预料之中的错误。消息会原样交给模型，所以要写成它能照着改的话。"""


def set_root(path) -> None:
    global ROOT
    ROOT = Path(path).resolve()


def resolve(rel: str) -> Path:
    """只允许访问 ROOT 以内的路径。"""
    path = (ROOT / rel).resolve()
    if not path.is_relative_to(ROOT):
        raise ToolError(f"路径 {rel} 在项目目录外面，不能访问。路径要相对于项目根目录，比如 docs/api.md。")
    return path


def list_files(path: str = ".", depth: int = 2) -> str:
    base = resolve(path)
    if not base.exists():
        raise ToolError(f"目录 {path} 不存在。先用 list_files 看看项目根目录有什么。")
    if base.is_file():
        raise ToolError(f"{path} 是文件，不是目录。要看内容用 read_file。")
    depth = max(1, min(int(depth), 4))
    lines = []

    def walk(folder: Path, level: int) -> None:
        for p in sorted(folder.iterdir(), key=lambda p: (p.is_file(), p.name)):
            if p.name in SKIP_DIRS:
                continue
            lines.append("  " * level + p.name + ("/" if p.is_dir() else ""))
            if p.is_dir() and level + 1 < depth:
                walk(p, level + 1)

    walk(base, 0)
    if not lines:
        return "（空目录）"
    if len(lines) > MAX_ENTRIES:
        hidden = len(lines) - MAX_ENTRIES
        lines = lines[:MAX_ENTRIES] + [f"……还有 {hidden} 项没列出。用 path 参数只看某个子目录。"]
    return "\n".join(lines)


def read_file(path: str, start_line: int = 1, max_lines: int = MAX_LINES) -> str:
    file = resolve(path)
    if not file.exists():
        raise ToolError(f"找不到文件 {path}。用 list_files 看看目录里有什么，或者用 search 按关键词找。")
    if file.is_dir():
        raise ToolError(f"{path} 是目录。用 list_files 看它下面有什么。")
    try:
        lines = file.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        raise ToolError(f"{path} 不是 UTF-8 文本文件，读不了。") from None
    total = len(lines)
    if total == 0:
        return "（空文件）"
    start = max(1, int(start_line))
    if start > total:
        raise ToolError(f"{path} 只有 {total} 行，start_line={start} 超出范围了。")
    end = min(total, start + max(1, min(int(max_lines), MAX_LINES)) - 1)
    body = "\n".join(f"{n:>4}| {lines[n - 1]}" for n in range(start, end + 1))
    if end < total:
        body += f"\n（共 {total} 行，这里是第 {start}–{end} 行。要看后面，用 start_line={end + 1} 接着读。）"
    return body


def search(keyword: str, path: str = ".") -> str:
    if not keyword.strip():
        raise ToolError("keyword 不能为空。")
    base = resolve(path)
    if not base.exists():
        raise ToolError(f"{path} 不存在。不确定的话，path 留空就是搜整个项目。")
    if base.is_file():
        files = [base]
    else:
        files = sorted(p for p in base.rglob("*") if p.is_file() and not SKIP_DIRS & set(p.relative_to(ROOT).parts))
    needle = keyword.lower()
    hits = []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue  # 跳过二进制文件
        for n, line in enumerate(text.splitlines(), 1):
            if needle in line.lower():
                hits.append(f"{f.relative_to(ROOT).as_posix()}:{n}: {line.strip()[:200]}")
    if not hits:
        return f"没有找到包含「{keyword}」的行。换个更短的词、同义词，或者代码里可能用的英文名再试。"
    result = "\n".join(hits[:MAX_HITS])
    if len(hits) > MAX_HITS:
        result += f"\n（共 {len(hits)} 处，只显示前 {MAX_HITS} 处。换个更具体的词，或者用 path 缩小范围。）"
    return result


def _strip_line_numbers(snippet: str) -> str:
    """如果模型把 read_file 带的行号（如 '  12| '）也抄进了片段，自动替它剥掉。"""
    lines = snippet.splitlines(keepends=True)
    non_empty = [ln for ln in lines if ln.strip()]
    if non_empty and all(LINE_PREFIX.match(ln) for ln in non_empty):
        return "".join(LINE_PREFIX.sub("", ln, count=1) for ln in lines)
    return snippet


def plan_edit(path: str, old_text: str, new_text: str) -> tuple[Path, str, str]:
    """检查一次修改能不能做，返回（文件、改前内容、改后内容），不写盘。审批时用它生成 diff。"""
    if not all(isinstance(x, str) for x in (path, old_text, new_text)):
        raise ToolError("path、old_text、new_text 都必须是字符串。")
    file = resolve(path)
    if not file.is_file():
        raise ToolError(f"找不到文件 {path}。新建文件请用 write_file。")
    if not old_text:
        raise ToolError("old_text 不能为空。新建文件请用 write_file。")
    before = file.read_text(encoding="utf-8")
    if before.count(old_text) == 0:
        stripped = _strip_line_numbers(old_text)
        if stripped != old_text and before.count(stripped) > 0:
            old_text, new_text = stripped, _strip_line_numbers(new_text)
    count = before.count(old_text)
    if count == 0:
        raise ToolError("文件里没找到 old_text。先用 read_file 看准确的原文再改，注意空格和缩进要一致。")
    if count > 1:
        raise ToolError(f"old_text 在文件里出现了 {count} 次。多带上下两三行代码，让它在文件里只出现一次。")
    return file, before, before.replace(old_text, new_text, 1)


def edit_file(path: str, old_text: str, new_text: str) -> str:
    file, _, after = plan_edit(path, old_text, new_text)
    file.write_text(after, encoding="utf-8")
    return f"已修改 {path}。"


def plan_write(path: str) -> Path:
    """检查能不能新建文件，返回目标路径，不写盘。审批前先拦住越界路径和已有文件。"""
    if not isinstance(path, str) or not path.strip():
        raise ToolError("path 不能为空。")
    file = resolve(path)
    if file.exists():
        raise ToolError(f"{path} 已经存在。修改已有文件请用 edit_file，只改需要改的部分。")
    return file


def write_file(path: str, content: str) -> str:
    if not isinstance(content, str):
        raise ToolError("content 必须是字符串。")
    file = plan_write(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(content, encoding="utf-8")
    return f"已新建 {path}（{len(content.splitlines())} 行）。"


def run_command(command: str) -> str:
    try:
        parts = shlex.split(command)
    except ValueError as e:
        raise ToolError(f"命令格式不对（{e}）。") from None
    if not parts:
        raise ToolError("command 不能为空。")
    if parts[0] in ("python", "python3"):
        parts[0] = sys.executable  # 用运行 Agent 的同一个 Python，免得找不到命令或者用错环境
    try:
        proc = subprocess.run(
            parts, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120
        )
    except subprocess.TimeoutExpired:
        raise ToolError("命令超过 120 秒还没结束，已经停止。") from None
    output = (proc.stdout + proc.stderr).strip()
    if len(output) > 4000:
        output = "……（前面省略）\n" + output[-4000:]  # 测试结果一般在最后，保留结尾
    return f"退出码：{proc.returncode}\n{output}"


FUNCTIONS = {
    "list_files": list_files,
    "read_file": read_file,
    "search": search,
    "edit_file": edit_file,
    "write_file": write_file,
    "run_command": run_command,
}

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "列出目录结构，默认往下看两层，子目录以 / 结尾，会跳过 .git、__pycache__ 这类目录。"
            "刚接触一个项目、或者不知道文件在哪时，先用它。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "目录的相对路径，不填就是项目根目录"},
                    "depth": {"type": "integer", "description": "往下看几层，默认 2，最多 4"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "读取文本文件，返回带行号的内容，每行的格式是「行号| 内容」。一次最多返回 200 行；"
            "文件更长时，结果末尾会说明总行数和下一次从哪一行接着读。只需要看某一段时，用 start_line 直接跳过去。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "文件的相对路径，比如 docs/api.md"},
                    "start_line": {"type": "integer", "description": "从第几行开始读，默认 1"},
                    "max_lines": {"type": "integer", "description": "最多读多少行，默认 200"},
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search",
            "description": "在项目里找包含某个关键词的行，返回「文件路径:行号: 这一行的内容」，最多 50 处。"
            "不区分大小写，不支持正则。适合找函数名、配置项、报错信息、状态码这类具体的词；"
            "找到位置以后，再用 read_file 读上下文。",
            "parameters": {
                "type": "object",
                "properties": {
                    "keyword": {"type": "string", "description": "要找的词，越具体越好"},
                    "path": {"type": "string", "description": "只在这个目录或文件里找，不填就是整个项目"},
                },
                "required": ["keyword"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "edit_file",
            "description": "修改已有文件：把文件里的原代码片段 old_text 替换成 new_text。"
            "old_text 在文件里必须只出现一次（多带上下两三行即可唯一定位）。修改前会请用户确认。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "文件的相对路径"},
                    "old_text": {"type": "string", "description": "要替换的原代码片段，多带几行上下文让它唯一"},
                    "new_text": {"type": "string", "description": "替换成的新代码片段"},
                },
                "required": ["path", "old_text", "new_text"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "新建一个文件并写入内容。不能覆盖已有文件，改已有文件请用 edit_file。写入前会请用户确认。",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "新文件的相对路径"},
                    "content": {"type": "string", "description": "文件的完整内容"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_command",
            "description": "在项目根目录执行一条命令，返回退出码和输出。只允许跑测试："
            "python -m unittest discover -s tests。执行前会请用户确认。",
            "parameters": {
                "type": "object",
                "properties": {"command": {"type": "string", "description": "要执行的命令"}},
                "required": ["command"],
            },
        },
    },
]


def parse_args(arguments: str) -> dict:
    """解析模型给的参数。模型给的是一个 JSON 字符串，可能不合法。"""
    try:
        args = json.loads(arguments or "{}")
    except json.JSONDecodeError as e:
        raise ToolError(f"参数不是合法的 JSON（{e}）。请重新调用，参数要是一个 JSON 对象。") from None
    if not isinstance(args, dict):
        raise ToolError('参数要是一个 JSON 对象，比如 {"path": "README.md"}。')
    return args


def execute(name: str, args: dict) -> str:
    if name not in FUNCTIONS:
        raise ToolError(f"没有名为 {name} 的工具。能用的工具：{'、'.join(FUNCTIONS)}。")
    try:
        return FUNCTIONS[name](**args)
    except (TypeError, ValueError) as e:  # 参数名写错、类型不对
        raise ToolError(f"参数不对（{e}）。请对照工具说明里的参数重新调用。") from None


def call_tool(name: str, arguments: str) -> str:
    """执行一次工具调用。不管成功还是失败，都返回一段给模型看的文字。"""
    try:
        return execute(name, parse_args(arguments))
    except ToolError as e:
        return f"出错：{e}"
    except Exception as e:  # 预料之外的错误：类型和信息都交给模型，也方便你排查
        return f"出错：{type(e).__name__}: {e}"
