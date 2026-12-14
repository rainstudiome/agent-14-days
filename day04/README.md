# 14 天入门 Agent 开发 D4 ｜ 工具设计：Agent 好不好用，一半看工具

> 代码仓库：[https://github.com/rainstudiome/agent-14-days](https://github.com/rainstudiome/agent-14-days) ，本篇代码在 `day04/` 目录。

昨天最后留了个问题：问"笔记太长时，接口返回什么状态码"，Agent 答不上来，或者答错。答案明明就在 `docs/api.md` 里。

循环没问题，模型也没问题，问题出在工具上。Anthropic 的工程团队专门写过一篇《Writing effective tools for agents》，讲的就是这件事：工具是给模型用的，要照着模型的用法来设计，而不是照着写程序的习惯。

## 今天的目标

1. 找出第 3 天的工具哪里不好用。
2. 学会工具设计的六条通用原则，照着重写三个工具。
3. 用同一个问题对比新旧工具，亲眼看到差别。
4. 用 MCP 把工具接进 DeepSeek Harness。

预计用时：60–90 分钟。

## 一、第 3 天的工具有什么问题

| 问题                               | 后果                     |
| -------------------------------- | ---------------------- |
| `read_file` 只给前 4000 个字，而且没有告诉模型 | 模型不知道后面还有，只能猜          |
| 没有搜索                             | 想找"422"在哪，只能把文件一个个读完   |
| `list_files` 只看一层                | 要一层层点进去，多花好几轮          |
| 出错时返回 Python 的报错原文               | 模型不知道该怎么改；还把你电脑上的路径暴露了 |

看一眼最后一条。第 3 天读一个不存在的文件时，模型收到的是这样一句话：

```
出错：[Errno 2] No such file or directory: '/Users/你的用户名/……/sample_repo/src/main.py'
```

对模型来说，这句话只说了"出错了"，没说"接下来该怎么办"。对你来说，它把你电脑上的完整路径（包括用户名）发给了模型服务商。

## 二、工具设计的六条原则

综合 Anthropic（*Writing effective tools for agents*、*Building effective agents*）、OpenAI（*Function calling*、*Define tools*）和 MCP 社区的工程实践，给 Agent 设计工具，有六条通用的原则：

**1. 按任务设计，少而精、边界清晰。** 不要把底层 API 或系统命令原样包成一堆细碎工具，而是按模型要完成的工作流来划粒度，把固定串联的步骤合并成一个工具。工具数量越少、职责越不重叠，模型越不容易选错；工具多的时候用命名空间（如 `repo-tools`、`github_*`）划清边界。比如模型要找"状态码在哪"，给它一个 `search` 工具，而不是让它用 `read_file` 把文件挨个读完。

**2. 说明和参数定义就是提示词，要过得去"实习生测试"。** 工具的 `description`、参数名和 schema 会直接进到模型的上下文。写说明时假设对方是个刚入职的新人：只看这份说明，能不能知道什么时候用、什么时候别用、返回什么格式、有什么限制？参数名也要消除歧义（比如用 `user_id` 而不是模糊的 `user`）。

**3. 接口防呆，把确定性逻辑留在代码里。** Anthropic 在工程博客里借用了制造业的"防呆设计（Poka-yoke）"：与其靠文字反复叮嘱模型"别传错"，不如从接口上让它很难调错。能用枚举（`enum`）、严格类型和合理默认值拦住的非法状态，就别放成自由文本；程序自己已经知道的信息（比如项目根目录 `ROOT`、当前登录用户），直接由代码注入，别让模型去猜。

**4. 返回值高信噪比、省上下文。** 上下文窗口是稀缺资源，工具返回的每个字都在花 token、分散模型注意力。只返回对下一步决策有用的信息（如带行号的代码、人类可读的名称而非无意义的内部 ID），主动过滤 `.git`、`__pycache__` 这类噪音；结果可能很长时，提供分页、过滤或范围参数，超过上限就截断，并附上"路标"（一共多少、当前是哪段、怎么看下一段或缩小范围）。

**5. 出错信息要能照着改，不泄露内部细节。** 模型调错参数、找错路径是常态。不要把底层堆栈、模糊的错误码或本机敏感路径（如 `/Users/你的用户名/...`）直接甩给模型，而是返回一句它能据此纠错的话：哪里不对、下一步可以换什么参数或改用哪个工具。

**6. 读写分离，安全边界由代码兜底。** 只读查询和会修改状态、不可逆的操作要拆成不同工具（MCP 里还会用 `readOnlyHint`、`destructiveHint` 等标注风险），方便模型和人区分后果。但说明和标注都只是提示，路径不能越界、哪些目录能访问、执行前要不要审批，必须由代码强制拦住——今天这三个工具都是只读的，路径越界由 `resolve` 拦住；明天加上写文件和执行命令，会重点展开权限控制。

## 三、照着六条原则重写工具

打开 `day04/tools.py`。工具变成了三个：`list_files`、`read_file`、`search`。挑几处看。

### 读文件：带行号，分段读，截断时说清楚

```python
def read_file(path: str, start_line: int = 1, max_lines: int = MAX_LINES) -> str:
    file = resolve(path)
    if not file.exists():
        raise ToolError(f"找不到文件 {path}。用 list_files 看看目录里有什么，或者用 search 按关键词找。")
    if file.is_dir():
        raise ToolError(f"{path} 是目录。用 list_files 看它下面有什么。")
    ...
    end = min(total, start + max(1, min(int(max_lines), MAX_LINES)) - 1)
    body = "\n".join(f"{n:>4}| {lines[n - 1]}" for n in range(start, end + 1))
    if end < total:
        body += f"\n（共 {total} 行，这里是第 {start}–{end} 行。要看后面，用 start_line={end + 1} 接着读。）"
    return body
```

几个变化：

- **多了两个参数**：`start_line` 从第几行开始读，`max_lines` 最多读多少行。模型可以直接跳到文件的某一段。
- **每行前面加行号**：`f"{n:>4}| ..."` 把行号右对齐成 4 位，后面跟一个竖线。读出来是这样：
  ```
     1| """tinynotes 的配置。带环境变量的项，都可以在启动时覆盖。"""
     2| import os
  ```
- **最后一行是"路标"**：文件没读完时，告诉模型总行数、现在读到哪、下一次从哪接着读。

> 小知识：`f"{n:>4}"` 是 Python 的格式化写法，`>4` 表示右对齐、占 4 个字符宽。`f"..."` 叫 f-string，花括号里可以直接写变量。

### 搜索：返回"文件:行号: 内容"

`search` 在整个项目里找包含关键词的行，结果长这样：

```
docs/api.md:275: | 422 | 笔记正文超过 2000 个字符（`config.MAX_NOTE_LENGTH`） | 缩短正文，或者拆成多条笔记 |
tinynotes/server.py:161: - 正文超过 config.MAX_NOTE_LENGTH 个字符：422（Unprocessable Entity）
```

模型拿到位置以后，再用 `read_file` 带着 `start_line` 去读上下文。这是"先定位，再细读"，和你用编辑器的全局搜索是一个思路。

搜索结果最多 50 条，超过了会提示"共多少处，只显示前 50 处，换个更具体的词"。这也是第 4 条原则（高信噪比、省上下文）的具体做法：超出上限时截断，同时告诉模型怎么缩小范围。

### 出错信息：说清楚下一步

| 情况 | 第 3 天 | 第 4 天 |
|---|---|---|
| 文件不存在 | `[Errno 2] No such file or directory: '/Users/…'` | 找不到文件 src/main.py。用 list_files 看看目录里有什么，或者用 search 按关键词找。 |
| 把文件当成目录 | `[Errno 20] Not a directory` | README.md 是文件，不是目录。要看内容用 read_file。 |
| 参数不是合法的 JSON | 程序崩溃 | 参数不是合法的 JSON（……）。请重新调用，参数要是一个 JSON 对象。 |
| 路径跑出了项目 | 只能访问项目目录以内的路径 | 路径 ../../etc/passwd 在项目目录外面，不能访问。路径要相对于项目根目录，比如 docs/api.md。 |

这些"预料之中的错误"用一个专门的异常 `ToolError` 抛出：

```python
class ToolError(Exception):
    """预料之中的错误。消息会原样交给模型，所以要写成它能照着改的话。"""
```

执行工具的地方也拆成了三步：解析参数、执行、出错时变成一段话。

```python
def call_tool(name: str, arguments: str) -> str:
    """执行一次工具调用。不管成功还是失败，都返回一段给模型看的文字。"""
    try:
        return execute(name, parse_args(arguments))
    except ToolError as e:
        return f"出错：{e}"
    except Exception as e:  # 预料之外的错误：类型和信息都交给模型，也方便你排查
        return f"出错：{type(e).__name__}: {e}"
```

不管成功还是失败，返回的都是一段模型能读懂的文字。

### 工具说明：写给模型看的说明书

以 `search` 为例：

```python
"description": "在项目里找包含某个关键词的行，返回「文件路径:行号: 这一行的内容」，最多 50 处。"
"不区分大小写，不支持正则。适合找函数名、配置项、报错信息、状态码这类具体的词；"
"找到位置以后，再用 read_file 读上下文。",
```

什么时候用、返回什么、有什么限制、下一步做什么，都写在里面了。

## 四、换上新工具，再问一次

`day04/agent.py` 的循环和第 3 天一模一样，只是把执行工具的部分换成了 `tools.call_tool`：

```python
for call in msg.tool_calls:
    print(f"[第 {step} 轮] {call.function.name}({call.function.arguments})")
    result = tools.call_tool(call.function.name, call.function.arguments)
    messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
```

系统提示词也多了几条，教模型怎么用这几个工具：

```
- 不知道东西在哪，先用 search 按关键词找，或者用 list_files 看目录。
- 文件很长时，read_file 只返回一段；需要的话接着往后读。
- 回答时说明依据：在哪个文件、第几行。
- 项目里找不到答案，就直接说找不到。
```

运行：

```bash
uv run day04/agent.py "笔记太长时，接口返回什么状态码？"
```

**应该看到**类似这样的输出：

```
[第 1 轮] list_files({"path": "."})
[第 1 轮] search({"keyword": "太长"})
[第 2 轮] read_file({"path": "tinynotes/server.py", "start_line": 140, "max_lines": 60})
[第 2 轮] search({"keyword": "413"})
[第 3 轮] read_file({"path": "docs/api.md", "start_line": 260, "max_lines": 30})
[第 3 轮] search({"keyword": "MAX_NOTE_LENGTH"})
**笔记正文过长时，接口返回 422（Unprocessable Entity）。**

依据：

- `tinynotes/server.py:167-171`：`_validate_note` 中，正文去掉首尾空白后，如果 `len(body) > config.MAX_NOTE_LENGTH`，就抛出 `ApiError(HTTPStatus.UNPROCESSABLE_ENTITY, ...)`……
- 长度上限在 `tinynotes/config.py:11`：`MAX_NOTE_LENGTH = 2000`。
- `docs/api.md:275` 的错误码表：422 表示「笔记正文超过 2000 个字符」……

⚠️ 注意别和 **413** 搞混：413 是**整个请求体**超过 64 KB（`config.MAX_BODY_BYTES`）时返回的……
```

三轮就找到了，还给出了出处：先搜关键词，再按行号只读那一段，最后用搜索核对数字。它还顺手分清了 413 和 422，这是因为搜索结果带着行号和上下文，它能看清两个检查是分开的。循环一行没改，换的只是工具。

## 五、实验

1. **删掉说明。** 把三个工具的 `description` 都改成空字符串，再问同一个问题。模型还会用 `start_line` 吗？还会先搜索再读吗？
2. **让它翻页。** 把 `tools.py` 里的 `MAX_LINES` 改成 50，问一个答案在长文件后半段的问题，比如"请求体太大时返回什么状态码"，看模型会不会照着提示接着往后读。
3. **给个错路径。** 问"看看 src/main.py 里写了什么"，对比第 3 天，看模型拿到新的报错以后怎么做。

## 六、在 DeepSeek Harness 里用上这三个工具

前面三个工具写在 `tools.py` 里，只有我们自己的 `agent.py` 能调。如果想让 DeepSeek Harness 这类现成的 AI 客户端也用上它们，得解决一个问题：客户端怎么知道你有哪些工具、每个工具要传什么参数、怎么把结果拿回去？

**MCP（Model Context Protocol，模型上下文协议）** 就是用来统一这件事的。它相当于一套"工具插座标准"：我们把自己的工具包装成一个 MCP 服务，DeepSeek Harness、Claude Code 等支持 MCP 的客户端，就能用同一套方式发现工具、读取参数说明并发起调用。

![DeepSeek Harness、Claude Code 和自己的 Agent 都可以连接同一个 MCP 服务](images/mcp.png)

> 你可以把整条链路拆成两段来看：模型想查默认端口时，还是通过第 2 天学过的 **Function Calling** 告诉 Harness"我要调 `search` 查 `TINYNOTES_PORT`"；Harness 收到后，再通过 **MCP** 把请求转给我们的 Python 脚本，拿到结果后交回给模型。

### 第一步：看懂 MCP 服务端怎么包装工具

打开 [mcp_server.py](mcp_server.py)。它没有重写任何搜索逻辑，只是给 `tools.py` 里的三个函数套了一层 MCP 外壳。以 `search` 为例：

```python
@mcp.tool(description=DESCRIPTIONS["search"])
def search(
    keyword: Annotated[str, Field(description="要找的词，越具体越好")],
    path: Annotated[str, Field(description="只在这个目录或文件里找，不填就是整个项目")] = ".",
) -> str:
    return run(tools.search, keyword, path)
```

只看三点就够了：

- **复用工具说明，省去手写 JSON 格式**：工具说明还是要靠人写好——这里 `description=DESCRIPTIONS["search"]` 直接复用了 `tools.py` 里的描述，参数说明也写在 `Field(description=...)` 里。`@mcp.tool` 省掉的不是写描述，而是不用像前面那样手写一大段嵌套的 `TOOLS` JSON 结构，MCP 框架会自动把函数签名和描述拼成标准格式交给客户端。
- **复用原工具和报错提示**：真正干活的还是 `tools.search`。外面的 `run(...)` 会把第三部分写的 `ToolError` 转成 MCP 认识的错误，确保纠错提示能原样传给模型。
- **怎么和客户端通信**：脚本最后一行 `mcp.run()` 默认走 `stdio`（标准输入/输出）。意思是你不用手动运行它——Harness 会在后台启动这个 Python 脚本，双方通过输入输出流直接对话。正因如此，调试时不要往标准输出里 `print`，否则会打乱通信（日志要写到标准错误）。

### 第二步：把工具接进 DeepSeek Harness

按下面 4 步操作即可：

**1. 安装依赖，并查好两个路径备用**

在课程仓库根目录打开终端，先运行 `uv sync` 确保依赖装齐。接着查出两样东西：**`uv` 的绝对路径**和**课程仓库的绝对路径**。

- **macOS / Linux**：
  ```bash
  command -v uv   # 例如输出：/opt/homebrew/bin/uv
  pwd             # 例如输出：/Users/你的名字/agent-14-days
  ```
- **Windows (PowerShell)**：
  ```powershell
  (Get-Command uv).Source   # 例如输出：C:\Users\你的名字\.local\bin\uv.exe
  Get-Location              # 例如输出：D:\code\agent-14-days
  ```

把这两条路径记下来，下一步要填进配置文件。

**2. 打开 DeepSeek Harness 的配置文件**

打开 DeepSeek Harness 桌面版，点左下角账号菜单里的「设置」，再点窗口右上角的「打开配置文件」。

![DeepSeek Harness 设置窗口右上角的「打开配置文件」按钮](images/harness-settings.png)

这会打开桌面端的配置文件 `cordis.patch.yml`。

**3. 贴入配置，替换里面的 3 处路径**

在 `cordis.patch.yml` 里加入下面这段内容：
- 如果文件里是空的，或者只有 `[]`，直接**全部替换**成下面这段。
- 如果文件里已经有其他配置，就**追加到末尾**。

只需要改带注释的 **3 处路径**，其他行原样照抄即可：

```yaml
- insert:
    - id: mcp-repo-tools
      name: '@deepseek-ai/dsh-mcp-client'
      config:
        serverName: repo-tools
        transport: stdio
        command: '/把这里换成 uv 的绝对路径'         # ① 改成第 1 步查到的 uv 路径
        args:
          - --directory
          - '/把这里换成仓库的绝对路径'              # ② 改成第 1 步查到的仓库路径
          - run
          - day04/mcp_server.py
          - '/把这里换成仓库的绝对路径/sample_repo'  # ③ 仓库路径后面拼上 /sample_repo
```

> 这段配置看起来有点长，其实就干两件事：
>
> - 顶部的 `- insert:` **不能省**——`cordis.patch.yml` 是补丁文件，加上 `- insert:` 才表示“新增一个插件”；如果直接写 `- id:`，Harness 会以为你要修改已有插件，启动时会报找不到对应 `id`。
> - 下面的 `command` 和 `args` 合起来，就是让 Harness 在后台帮你执行 `uv --directory <仓库路径> run day04/mcp_server.py <仓库路径>/sample_repo`。其中 `--directory` 让 `uv` 去课程仓库找脚本和依赖，最后的 `sample_repo` 是交给工具读取的练习项目。

**4. 保存配置，新开会话**

保存 `cordis.patch.yml`，回到 DeepSeek Harness 新开一个会话（如果没有生效，完全重启一次 Harness 即可）。

### 第三步：发一条消息，验证是否接通

在新的对话框里输入：

> 请只用 repo-tools 的 search 工具，在 tinynotes/config.py 里搜索 TINYNOTES_PORT。默认端口是多少？请给出文件和行号。

**应该看到**：模型答出默认端口是 **8080**，并指出在 `tinynotes/config.py` 第 5 行。

如果想确认它真的调了我们的工具，在回复里依次展开「已完成，用时…」「已调用工具」和「工具调用」。可以看到它调用了 `mcp__repo-tools__search`，传入了关键词和文件路径，拿回的正是 `tinynotes/config.py` 第 5 行源码：

![中文版 DeepSeek Harness 的工具调用详情，显示搜索参数和含有默认端口 8080 的原始代码行](images/harness-search.png)

## 今天记住三件事

1. 工具是给模型用的，不是照搬底层接口：按任务划粒度，把说明当提示词写，用接口和代码把错拦住。
2. 工具的返回和报错都在替模型指路：只给有用的信息省上下文，太长就分段留路标，出错了就说清怎么改。
3. MCP 统一了工具的接法：同一份工具写一次，自己的 Agent 和别的 AI 应用都能直接用。

## 练习

1. 给 `search` 加一个参数，只搜某种后缀的文件，比如 `.py`。

   提示：在 `files = sorted(...)` 那里加一个过滤条件 `p.suffix == suffix`，别忘了在 `TOOLS` 里加上这个参数的说明。
2. 对照 Anthropic 那篇文章，给三个工具的说明挑挑毛病，改一版，再跑一遍上面的问题对比。
3. 把 `mcp_server.py` 接进你常用的客户端，问它一个关于 sample_repo 的问题。

参考答案和代码在 [`tests/`](tests/) 目录，先自己做一遍再看。

## 明天

只能看、不能改，还不够用。明天让它改文件、跑测试，同时加上权限：动手之前，先问你。

## 参考

- Anthropic，Writing effective tools for agents — with agents：[https://www.anthropic.com/engineering/writing-tools-for-agents](https://www.anthropic.com/engineering/writing-tools-for-agents)
- MCP 官网：[https://modelcontextprotocol.io](https://modelcontextprotocol.io)
- MCP Python SDK：[https://github.com/modelcontextprotocol/python-sdk](https://github.com/modelcontextprotocol/python-sdk)
- MCP Inspector：[https://github.com/modelcontextprotocol/inspector](https://github.com/modelcontextprotocol/inspector)
- [DeepSeek Harness MCP 客户端配置](https://github.com/deepseek-ai/deepseek-harness/blob/master/packages/mcp/mcp-client/README.zh.md)
