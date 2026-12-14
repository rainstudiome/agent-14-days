"""第 4 天练习 1 的参考答案：给 search 加一个 suffix 参数，只搜某种后缀的文件。

在 day04/tools.py 的基础上只改两处：search 函数多接一个 suffix，TOOLS 里补上参数说明。
运行：uv run day04/tests/search_suffix.py
      uv run day04/tests/search_suffix.py "你自己的问题"
"""

import copy
import os
import sys
from pathlib import Path

DAY04 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DAY04))

import agent  # noqa: E402
import tools  # noqa: E402


def normalize_suffix(suffix: str) -> str:
    """防呆：不管模型传 '.py'、'py' 还是 '.PY'，都统一成 '.py'。"""
    s = suffix.strip().lower()
    if not s:
        return ""
    return s if s.startswith(".") else f".{s}"


def search(keyword: str, path: str = ".", suffix: str = "") -> str:
    if not keyword.strip():
        raise tools.ToolError("keyword 不能为空。")
    base = tools.resolve(path)
    if not base.exists():
        raise tools.ToolError(f"{path} 不存在。不确定的话，path 留空就是搜整个项目。")
    ext = normalize_suffix(suffix)
    if base.is_file():
        files = [base] if not ext or base.suffix.lower() == ext else []
    else:
        files = sorted(
            p
            for p in base.rglob("*")
            if p.is_file()
            and not tools.SKIP_DIRS & set(p.relative_to(tools.ROOT).parts)
            and (not ext or p.suffix.lower() == ext)
        )
    if not files:
        raise tools.ToolError(f"在 {path} 下没有找到后缀为 {ext} 的文件。可以先用 list_files 看看项目里有哪些文件。")
    needle = keyword.lower()
    hits = []
    for f in files:
        try:
            text = f.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue  # 跳过二进制文件
        for n, line in enumerate(text.splitlines(), 1):
            if needle in line.lower():
                hits.append(f"{f.relative_to(tools.ROOT).as_posix()}:{n}: {line.strip()[:200]}")
    if not hits:
        scope = f"后缀为 {ext} 的文件里" if ext else "项目里"
        tip = "可以去掉 suffix 搜全部文件，或者" if ext else ""
        return f"在{scope}没有找到包含「{keyword}」的行。{tip}换个更短的词、同义词，或者代码里的英文名再试。"
    result = "\n".join(hits[: tools.MAX_HITS])
    if len(hits) > tools.MAX_HITS:
        result += (
            f"\n（共 {len(hits)} 处，只显示前 {tools.MAX_HITS} 处。换个更具体的词，或者用 path、suffix 缩小范围。）"
        )
    return result


# 替换 search 函数，并在 TOOLS 的参数说明里加上 suffix
tools.search = search
tools.FUNCTIONS["search"] = search
tools.TOOLS = copy.deepcopy(tools.TOOLS)
for item in tools.TOOLS:
    if item["function"]["name"] == "search":
        item["function"]["parameters"]["properties"]["suffix"] = {
            "type": "string",
            "description": "只搜这种后缀的文件，比如 .py 或 .md；不填就是搜所有文本文件",
        }

DEFAULT_QUESTION = "只看 Python 代码（不要看文档），接口一共会抛出哪几种 HTTP 错误状态码？列出状态码和所在行号。"

if __name__ == "__main__":
    tools.set_root(os.environ.get("REPO") or DAY04.parent / "sample_repo")
    question = " ".join(sys.argv[1:]) or DEFAULT_QUESTION
    print(f"问题：{question}\n")
    print(agent.run(question))
