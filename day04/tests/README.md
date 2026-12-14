# 第 4 天练习：参考答案

> 题目见 [第 4 天文章](../README.md#练习) 的最后。下面的输出是我用 `deepseek-flash` 跑出来的，模型每次走的步骤都不一样，以你自己跑出来的为准。

## 练习 1：给 `search` 加一个参数，只搜某种后缀的文件

代码：[`search_suffix.py`](search_suffix.py)

```bash
uv run day04/tests/search_suffix.py
```

按提示，在过滤文件的地方加上 `p.suffix == suffix` 就能跑。但照着正文讲的工具设计原则再想一步，有三个小坑值得顺手堵上。

**第一处：参数防呆（第 3 条原则）。**

模型有时候传 `".py"`，有时候传 `"py"`（不带点），偶尔还会传 `".PY"`。`Path("server.py").suffix` 拿到的是带点的小写 `".py"`，如果直接用 `==` 比，模型一传 `"py"` 就一条都搜不出来，还以为项目里没有。用一个小函数在代码里统一格式，比在说明里反复叮嘱"记得带点"稳得多：

```python
def normalize_suffix(suffix: str) -> str:
    """防呆：不管模型传 '.py'、'py' 还是 '.PY'，都统一成 '.py'。"""
    s = suffix.strip().lower()
    if not s:
        return ""
    return s if s.startswith(".") else f".{s}"
```

**第二处：没搜到时把原因分清楚（第 5 条原则）。**

加了后缀过滤以后，"0 条结果"有两种完全不同的原因：

1. **项目里压根没有这种后缀的文件**（比如模型传了 `.ts` 或 `.go`）——直接抛 `ToolError`，提示它先用 `list_files` 看项目里有什么文件。
2. **有 `.py` 文件，但里面没出现这个词**（比如配置写在 `.md` 或 `.toml` 里）——返回里写明"在后缀为 `.py` 的文件里没有找到"，提醒它可以去掉 `suffix` 搜全部文件。

```python
if not files:
    raise tools.ToolError(f"在 {path} 下没有找到后缀为 {ext} 的文件。可以先用 list_files 看看项目里有哪些文件。")
...
if not hits:
    scope = f"后缀为 {ext} 的文件里" if ext else "项目里"
    tip = "可以去掉 suffix 搜全部文件，或者" if ext else ""
    return f"在{scope}没有找到包含「{keyword}」的行。{tip}换个更短的词、同义词，或者代码里的英文名再试。"
```

**第三处：在 `TOOLS` 里补上参数说明（第 2 条原则）。**

```python
"suffix": {
    "type": "string",
    "description": "只搜这种后缀的文件，比如 .py 或 .md；不填就是搜所有文本文件",
},
```

`suffix` 不是必填项，所以不用加进 `required`。

### 跑一次看效果

默认的问题专门要求只看代码、不看文档：

> 只看 Python 代码（不要看文档），接口一共会抛出哪几种 HTTP 错误状态码？列出状态码和所在行号。

不加 `suffix` 搜 `"PORT"` 或状态码时，`docs/api.md`、`docs/deploy.md` 里的表格和说明会一起涌进来；加上 `suffix` 以后，看模型怎么调：

```
[第 1 轮] list_files({})
[第 2 轮] search({"keyword": "status", "suffix": ".py"})
[第 2 轮] search({"keyword": "HTTPStatus", "suffix": ".py"})
[第 3 轮] read_file({"path": "tinynotes/server.py", "max_lines": 200})
[第 4 轮] search({"keyword": "ApiError", "suffix": ".py"})
[第 4 轮] search({"keyword": "raise", "suffix": ".py", "path": "tinynotes/storage.py"})
只看 Python 代码的话，所有错误状态码都定义在 `tinynotes/server.py` 中；抛出错误的入口是 `ApiError`（定义在第 25–31 行），随后由 `_dispatch` 统一捕获（第 92–100 行）。`storage.py`、`utils.py`、`__main__.py` 里没有任何 `raise`，也不涉及 `HTTPStatus`。

**一共 5 种错误状态码：**

| 状态码 | 含义 | 抛出行号 |
|---|---|---|
| **400** `BAD_REQUEST` | `缺少查询参数 q`（搜索） | 60 |
| | `参数 page 必须是整数`（`_int_param`） | 120 |
| | `请求体不是合法的 JSON` | 151 |
| | `请求体必须是 JSON 对象` | 153 |
| | `缺少笔记正文 body`（`_validate_note`） | 165 |
| **404** `NOT_FOUND` | `笔记不存在`（GET /notes/<id>） | 66 |
| …… | …… | …… |
| **413** `REQUEST_ENTITY_TOO_LARGE` | `请求体太大`（超过 `config.MAX_BODY_BYTES`） | 146 |
| **422** `UNPROCESSABLE_ENTITY` | 笔记正文超过 `config.MAX_NOTE_LENGTH` | 168–171（状态码在第 169 行） |
| **500** `INTERNAL_SERVER_ERROR` | 兜底：`except Exception` 里返回"服务器内部错误" | 99 |
```

第 2 轮和第 4 轮的 4 次 `search`，模型全都自己带上了 `"suffix": ".py"`，一次文档都没碰，最后还顺手用 `path` + `suffix` 确认了 `storage.py` 里没有别的 `raise`。在真实项目里，Markdown 文档、测试快照、前端构建产物动辄占掉大半搜索结果，`suffix` 能帮模型省下不少无关上下文。

## 练习 2：给三个工具的说明挑毛病，改一版再对比

代码：[`compare_descriptions.py`](compare_descriptions.py)

```bash
uv run day04/tests/compare_descriptions.py          # 对比：原版说明 vs 改后说明
uv run day04/tests/compare_descriptions.py --all    # 连"删空说明"（正文实验 1）一起跑
```

### 原版说明还有哪些毛病

`day04/tools.py` 里的说明已经比第 3 天强很多了，但拿 Anthropic 文章里的"实习生测试"（一个刚入职、没看过你源码的人，只看这份说明能不能一次调对）去挑，还能抓出几处没说清的地方：

| 工具 | 原版说明没说清的地方 | 模型可能怎么踩坑 | 怎么改 |
|---|---|---|---|
| `list_files` | 没说和 `search` 怎么分工；没说超过 200 项会截断；`path` 没给例子 | 明明已经知道要找什么词，第 1 轮还是习惯性先列目录；有时传 `/tinynotes` 这种带斜杠开头的路径 | 写明"已知关键词时直接用 `search`，只在摸清整体结构时用它"，给 `'.'`、`'tinynotes'` 两个例子 |
| `read_file` | `max_lines` 只写了"默认 200"，没写取值范围是 `1–200`；没教它拿到搜索行号后读多宽合适 | 配合 `search` 时要么从第 1 行通读 200 行，要么切得太窄刚好把函数切两半，还得再读一轮 | 写明"配合 `search` 时，`start_line` 设在命中行往前 10–20 行、`max_lines` 设 40–80 行即可" |
| `search` | 没说**不支持空格分词**（传 `"笔记 太长"` 会按整串字面匹配）；没提醒中文问题在代码里多半是英文标识符 | 把两个词拼在一个 `keyword` 里搜出 0 条；只搜中文词漏掉代码里的 `MAX_NOTE_LENGTH` | 写明"一次只传一个词或连续片段，优先搜代码里的英文名、数字（如 `'422'`、`'MAX_'`）" |

完整的改后说明见 [`compare_descriptions.py`](compare_descriptions.py) 里的 `IMPROVED_TOOLS`。

### 同一个问题跑三遍对比

我用 `--all` 跑了一次默认问题（"笔记太长时，接口返回什么状态码？"），顺便把正文第五节实验 1（删掉全部说明）也放在一起比：

```
问题：笔记太长时，接口返回什么状态码？

=== 空说明（实验 1） ===
[第 1 轮] list_files({"path": ".", "depth": 2})
[第 1 轮] search({"keyword": "太长"})
[第 2 轮] read_file({"path": "tinynotes/server.py", "start_line": 120, "max_lines": 80})
[第 2 轮] search({"keyword": "错误码", "path": "docs"})
[第 3 轮] read_file({"path": "docs/api.md", "start_line": 260, "max_lines": 60})
[第 3 轮] search({"keyword": "MAX_NOTE_LENGTH"})
[第 4 轮] 给出回答：**422 Unprocessable Entity**

=== 原版说明 ===
[第 1 轮] list_files({"depth": 2})
[第 1 轮] search({"keyword": "413"})
[第 2 轮] search({"keyword": "MAX_BODY_BYTES"})
[第 2 轮] search({"keyword": "413", "path": "tinynotes"})
[第 3 轮] read_file({"path": "tinynotes/server.py", "start_line": 120, "max_lines": 50})
[第 3 轮] read_file({"path": "tinynotes/config.py"})
[第 4 轮] read_file({"path": "tinynotes/server.py", "start_line": 160})
[第 4 轮] read_file({"path": "docs/api.md", "start_line": 255, "max_lines": 40})
[第 5 轮] 给出回答：分两种情况，取决于“太长”指哪一层：

=== 改后说明 ===
[第 1 轮] list_files({"path": ".", "depth": 2})
[第 1 轮] search({"keyword": "MAX_NOTE_LENGTH"})
[第 2 轮] read_file({"path": "tinynotes/server.py", "start_line": 150, "max_lines": 35})
[第 2 轮] read_file({"path": "docs/api.md", "start_line": 262, "max_lines": 20})
[第 3 轮] 给出回答：笔记太长时，接口返回 **422 Unprocessable Entity**。

—— 对比小结 ——
空说明（实验 1）       请求模型 4 次｜调工具 6 次｜第 1 轮输入 496 token｜累计输入 5452 token
原版说明            请求模型 5 次｜调工具 8 次｜第 1 轮输入 770 token｜累计输入 8519 token
改后说明            请求模型 3 次｜调工具 4 次｜第 1 轮输入 944 token｜累计输入 4245 token
```

三组放在一起看，有三个挺有意思的现象：

1. **删空说明，模型居然还会用 `start_line` 和 `search`。** 这也是正文实验 1 的答案。原因有两个：一是第 2 天练习 3 讲过的，**函数名和参数名本身就是提示词**，`search`、`keyword`、`start_line`、`max_lines` 这几个名字起得直白，模型一猜就中；二是 `agent.py` 的系统提示词里还留着"先用 search 按关键词找……read_file 只返回一段"。如果你把参数名改成 `a`、`b`，它马上就不会分段读了。
2. **改后说明是怎么省下轮数的。** 看"原版说明"那次：模型第 1 轮先猜了个 `413` 去搜，追了半天请求体大小；第 3 轮读 `server.py` 从 120 行读 50 行，刚好停在第 169 行（`_validate_note` 被切了一半），第 4 轮只好从 160 行再读一遍。而"改后说明"提醒了"优先搜代码里的英文标识符"和"命中行往前留 10–20 行、读 40–80 行"，模型第 1 轮直接搜 `MAX_NOTE_LENGTH` 一击命中，第 2 轮精准读了 `server.py` 的 35 行和 `api.md` 的 20 行，3 轮收工。
3. **说明不是越长越好，每一句都有"底价"。** 看小结里的"第 1 轮输入"：空说明 496 token，原版 770 token，改后 944 token——说明每写长一点，**每一轮请求**都要多付一次这份底价。这次改后说明因为少走了两轮弯路，累计输入反而从 8519 降到了 4245；但如果写的是一堆正确的废话，没改变模型的行为，那就纯粹是每轮白交钱。

还要提醒一句：模型输出有随机性，只跑一道题、跑一次，看到的只是"说明怎么引导行为"，还不能下结论说改后版一定更好（你看上面那次，原版说明碰巧先猜了 413，比空说明还多绕了一圈）。真要证明一版工具说明更优，得拿一组题反复跑——第 7 天的评测专门干这件事。

## 练习 3：把 `mcp_server.py` 接进客户端，问一个问题

代码：[`mcp_client.py`](mcp_client.py)

正文第六节演示了 DeepSeek Harness 的接法。其他常用客户端的接法也大同小异，本质上都是告诉客户端同一条启动命令：

```
uv --directory /仓库的绝对路径 run day04/mcp_server.py /仓库的绝对路径/sample_repo
```

### 常用客户端怎么配

把下面配置里的 `/opt/homebrew/bin/uv` 和 `/仓库的绝对路径` 换成你电脑上的真实路径（查法见正文第六节第二步）。

- **Claude Code**（一行命令）：

  ```bash
  claude mcp add repo-tools -- /opt/homebrew/bin/uv --directory /仓库的绝对路径 run day04/mcp_server.py /仓库的绝对路径/sample_repo
  ```

  加完运行 `claude mcp list`，看到 `repo-tools` 状态正常，进对话直接问就行。

- **Cursor / Windsurf / Trae / Cherry Studio**（通用的 `mcpServers` JSON 格式）：

  在客户端的 MCP 设置里打开 JSON 配置（比如 Cursor 是 `.cursor/mcp.json` 或 `~/.cursor/mcp.json`），填：

  ```json
  {
    "mcpServers": {
      "repo-tools": {
        "command": "/opt/homebrew/bin/uv",
        "args": [
          "--directory",
          "/仓库的绝对路径",
          "run",
          "day04/mcp_server.py",
          "/仓库的绝对路径/sample_repo"
        ]
      }
    }
  }
  ```

- **没有顺手的客户端，先用官方调试器看一眼**：

  ```bash
  npx @modelcontextprotocol/inspector uv --directory /仓库的绝对路径 run day04/mcp_server.py
  ```

  浏览器打开弹出的地址，点 Connect → Tools → List Tools，就能在网页里点选三个工具、填参数、看返回原文和报错信息。

### 用 70 行代码自己写一个 MCP 客户端

好奇 DeepSeek Harness 和 Claude Code 在背后到底干了什么？直接跑 [`mcp_client.py`](mcp_client.py)：

```bash
uv run day04/tests/mcp_client.py
```

打开代码看一眼就会发现，**这个脚本完全没有 `import tools`**。它用 MCP Python SDK 2.x 的 `Client` 在后台启动 `day04/mcp_server.py`，只做了两步桥接，剩下的还是第 3 天那个循环：

1. **发现工具**：`await mcp_client.list_tools()` 从 `mcp_server.py` 拿到工具名、说明和 `input_schema`，转成模型认识的 `tools` 列表。
2. **转发调用**：模型要调工具时，`await mcp_client.call_tool(name, args)` 通过 `stdio` 发给 `mcp_server.py` 执行，把返回的文字塞回 `tool` 消息。

我跑的一次输出：

```
问题：默认端口和数据库文件名分别是什么？给出文件和行号。
通过 MCP 发现的工具： list_files、read_file、search
[第 1 轮] MCP 调用 list_files({"path": "."})
[第 1 轮] MCP 调用 search({"keyword": "port"})
[第 2 轮] MCP 调用 read_file({"path": "tinynotes/config.py"})
[第 2 轮] MCP 调用 read_file({"path": "docs/deploy.md"})
[第 3 轮] MCP 调用 read_file({"path": "tinynotes/storage.py", "max_lines": 30})

默认值和相关位置如下：

**1. 默认端口：`8080`**
- `tinynotes/config.py:5` — `PORT = int(os.environ.get("TINYNOTES_PORT", "8080"))`
- 实际绑定监听发生在 `tinynotes/server.py:124` — `server = ThreadingHTTPServer(("0.0.0.0", config.PORT), Handler)`……

**2. 默认数据库文件名：`notes.db`**
- `tinynotes/config.py:8` — `DB_PATH = os.environ.get("TINYNOTES_DB", "notes.db")`
- 实际使用处在 `tinynotes/storage.py:19` — `conn = sqlite3.connect(path or config.DB_PATH, ...)`……
```

看清这 70 行，MCP 就一点都不神秘了：**模型和客户端之间还是 Function Calling，客户端和工具脚本之间是 MCP**。

### 接入客户端时最常见的三个坑

1. **桌面客户端报 `spawn uv ENOENT` 或找不到命令。** 图形界面应用启动时，往往不会加载你在终端 `.zshrc` 里配的 `PATH`，只写 `"uv"` 找不到，所以 `command` 一定要填 `command -v uv` 查出来的绝对路径。
2. **在 `mcp_server.py` 或 `tools.py` 里加了 `print` 调试，结果客户端连不上。** `stdio` 模式下，标准输出就是传 JSON-RPC 消息的管道，多打一行字都会把协议搞坏；调试信息要写 `print("...", file=sys.stderr)`。
3. **客户端自己也有读文件工具，模型没调你的 `repo-tools`。** 像 Claude Code、Cursor 自带了文件工具，测试时可以在提问里点名："请只用 `repo-tools` 里的工具回答……"，就能确认走的是你刚接进去的 MCP 服务。
