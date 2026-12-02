"""第 4 天：把 tools.py 里的工具做成 MCP 服务。

写一次，Claude Code、Cursor、Trae、Cherry Studio 这类支持 MCP 的客户端都能用。
一般不用手动运行，由客户端启动它。接进 Claude Code：

    claude mcp add repo-tools -- uv --directory /仓库的绝对路径 run day04/mcp_server.py /仓库的绝对路径/sample_repo

调试：npx @modelcontextprotocol/inspector uv --directory /仓库的绝对路径 run day04/mcp_server.py

注意：
- 这里用的是 MCP Python SDK 2.x。1.x 里的 FastMCP，到 2.x 改名叫 MCPServer。
- stdio 模式下，标准输出就是和客户端通信的通道，不要 print，日志写到标准错误。
"""

import sys
from pathlib import Path
from typing import Annotated

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError as McpToolError
from pydantic import Field

import tools

tools.set_root(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent / "sample_repo")
DESCRIPTIONS = {t["function"]["name"]: t["function"]["description"] for t in tools.TOOLS}

mcp = MCPServer("repo-tools", instructions="查看一个代码仓库：列目录、读文件、按关键词搜索。只读，不会修改任何文件。")


def run(fn, *args) -> str:
    try:
        return fn(*args)
    except tools.ToolError as e:
        # 预料之中的错误要抛 ToolError，模型才看得到这段话；
        # 抛别的异常，模型只会收到一句笼统的 "Error executing tool"
        raise McpToolError(str(e)) from e


@mcp.tool(description=DESCRIPTIONS["list_files"])
def list_files(
    path: Annotated[str, Field(description="目录的相对路径，不填就是项目根目录")] = ".",
    depth: Annotated[int, Field(description="往下看几层，默认 2，最多 4")] = 2,
) -> str:
    return run(tools.list_files, path, depth)


@mcp.tool(description=DESCRIPTIONS["read_file"])
def read_file(
    path: Annotated[str, Field(description="文件的相对路径，比如 docs/api.md")],
    start_line: Annotated[int, Field(description="从第几行开始读，默认 1")] = 1,
    max_lines: Annotated[int, Field(description="最多读多少行，默认 200")] = 200,
) -> str:
    return run(tools.read_file, path, start_line, max_lines)


@mcp.tool(description=DESCRIPTIONS["search"])
def search(
    keyword: Annotated[str, Field(description="要找的词，越具体越好")],
    path: Annotated[str, Field(description="只在这个目录或文件里找，不填就是整个项目")] = ".",
) -> str:
    return run(tools.search, keyword, path)


if __name__ == "__main__":
    mcp.run()  # 默认走 stdio
