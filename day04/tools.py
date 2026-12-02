"""第 4 天：重新设计的工具。

和第 3 天比，改了五处：
1. read_file 带行号、能分段读；文件太长时，明确告诉模型"后面还有，从哪一行接着读"。
2. list_files 能往下看几层子目录，跳过 .git 这类没用的目录。
3. 新增 search：按关键词搜全项目，返回"文件:行号: 内容"。
4. 出错时返回模型能照着改的话，而不是 Python 的报错。
5. 每个工具的说明写清楚：什么时候用、返回什么、有什么限制。
"""

import json
from pathlib import Path

ROOT = Path(".").resolve()
SKIP_DIRS = {".git", ".venv", "venv", "__pycache__", "node_modules", ".idea", ".vscode"}
MAX_LINES = 200  # read_file 一次最多返回多少行
MAX_HITS = 50  # search 最多返回多少处
MAX_ENTRIES = 200  # list_files 最多列出多少项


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


FUNCTIONS = {"list_files": list_files, "read_file": read_file, "search": search}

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
