# 14 天入门 Agent 开发 D3 ｜ 不到 100 行，手写一个 Agent

> 代码仓库：[https://github.com/rainstudiome/agent-14-days](https://github.com/rainstudiome/agent-14-days) ，本篇代码在 `day03/agent.py`，一共 99 行。

昨天的脚本只能调一次工具。可真实的问题往往要好几步：先看目录，再读 README，发现答案不在里面，再去读配置文件。昨天最后那个实验你也看到了，模型还想接着查，脚本却结束了。

今天把它改成一个循环。这样，它就是一个 Agent 了。

Claude Code 和 DeepSeek Harness 打开就是这个循环，LangChain 把它写成了 `create_agent`。它们多出来的东西，比如更多的工具、更好的上下文管理、动手之前的审批，我们后面一天加一样。

## 今天的目标

1. 写出一个能自己翻文件、自己决定下一步的 Agent，整个文件不到 100 行。
2. 弄懂循环什么时候停：三个停止条件。
3. 做三个实验：每次拿掉循环里的一处，看它怎么失败，记住这行代码为什么不能省。

预计用时：今天开始，菜会比较硬，跟着走预计花费 60 分钟。

## 一、先看循环长什么样

先用大白话写一遍：

```
messages = [规则, 用户的问题]
最多转 10 圈：
    把 messages 发给模型
    把模型的回复追加进 messages
    如果模型没有要工具：它说的就是最终答案，打印出来，结束
    否则：逐个执行它要的工具，把结果追加进 messages，进入下一圈
转满 10 圈还没结束：停下来，告诉用户
```

和昨天比，只有两处变化：外面套了一个循环；结束的条件从"做完一轮"变成了"模型不再要工具"。

> 小知识：这个循环有个常见的名字，叫 ReAct（Reasoning + Acting，边想边做），来自 Yao 等人 2022 年的论文《ReAct: Synergizing Reasoning and Acting in Language Models》。论文里，模型在文字里写出"想法、动作、观察"，程序照着执行；现在的模型接口直接支持工具调用，"动作"变成了 `tool_calls`，"观察"就是 tool 消息。平时说的 ReAct，基本就是这个循环：区别只在于，现在的模型不一定把"想法"写出来，思考模型会把它放在单独的 `reasoning_content` 里（第 1 天讲过）。

## 二、逐段读代码

打开 `day03/agent.py`，从上往下分四段看。

### 第 1 段：准备工作

```python
load_dotenv()
client = OpenAI(base_url=os.environ["BASE_URL"], api_key=os.environ["API_KEY"])
MODEL = os.environ["MODEL"]
ROOT = Path(os.environ.get("REPO") or Path(__file__).resolve().parent.parent / "sample_repo").resolve()
MAX_STEPS = 10  # 停止条件：最多 10 轮，防止死循环
```

前三行和前两天一样。后两行是新的：

- `ROOT`：Agent 要看的项目在哪。默认是练习项目 `sample_repo`；如果你在命令前写了 `REPO=/某个路径`，就用那个路径。
- `MAX_STEPS`：最多转几圈。后面专门讲它。

> 小知识：`a or b` 的意思是"a 有值就用 a，没有就用 b"。`os.environ.get("REPO")` 在你没设置 REPO 时返回空值，于是用后面的默认路径。

### 第 2 段：两个工具和一条边界

```python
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
```

两个工具：

- `list_files`：列出一个目录里有什么，子目录后面加个 `/`，方便模型区分。
- `read_file`：读一个文件，只取前 4000 个字符。为什么要截？第 1 天说过，读进来的内容每一轮都要再发一遍，文件太大会很贵。（这个截法有个坑，今天最后会看到。）

`resolve` 这个函数值得多看一眼。模型给的路径可能是 `../../etc/passwd`，意思是"往上跳两层，去读系统的密码文件"。不管你在提示词里怎么叮嘱"只看项目里的文件"，模型都可能犯错，也可能被人骗。

`resolve` 把路径算成绝对路径，再检查它是不是还在 `ROOT` 里面，不在就直接报错。**能碰到什么，要由代码限定，不能靠提示词。** 第 5 天讲权限时会把这条原则展开。

### 第 3 段：工具说明，和一个小函数

```python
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
```

`TOOLS` 告诉模型有哪些工具、参数长什么样，格式和昨天一样。`FUNCTIONS` 是一张对照表：工具名对应哪个函数。模型说"我要调 read_file"，程序就从这张表里找到 `read_file` 函数去执行。

`assistant_message` 把模型的回复整理成下一轮要发回去的格式。它多处理了一种情况：有的思考模型要求把思考内容（`reasoning_content`）原样带回去，否则会报错。

### 第 4 段：循环

这是今天的主角：

```python
for step in range(1, MAX_STEPS + 1):
    resp = client.chat.completions.create(model=MODEL, messages=messages, tools=TOOLS)
    msg = resp.choices[0].message
    messages.append(assistant_message(msg))
    if not msg.tool_calls:  # 模型不再要工具，说明这就是最终回答
        print(msg.content)
        break
    for call in msg.tool_calls:  # 由程序执行工具，结果作为 tool 消息交还给模型
        print(f"[第 {step} 轮] {call.function.name}({call.function.arguments})")
        try:
            if call.function.name not in FUNCTIONS:
                raise ValueError(f"没有名为 {call.function.name} 的工具")
            result = FUNCTIONS[call.function.name](**json.loads(call.function.arguments or "{}"))
        except Exception as e:  # 出错也交还给模型：它看到错误，会自己换个做法
            result = f"出错：{e}"
        messages.append({"role": "tool", "tool_call_id": call.id, "content": result})
else:
    print(f"到了 {MAX_STEPS} 轮还没有最终回答，停止。")
```

一行一行看：

- `for step in range(1, MAX_STEPS + 1):`：`step` 依次是 1、2、……、10，最多转 10 圈。
- 前三行：发请求，拿到回复，把回复追加进对话。和昨天一样。
- `if not msg.tool_calls:`：模型没有要工具，说明它觉得可以回答了。打印答案，`break` 跳出循环。
- `for call in msg.tool_calls:`：模型要了工具，逐个执行。
- `if call.function.name not in FUNCTIONS`：模型可能编出一个不存在的工具名，要防着。
- `FUNCTIONS[...](**json.loads(...))`：查表找到函数，解析参数，调用。
- `except Exception as e:`：任何一步出错，都不让程序崩，而是把错误信息作为工具结果交给模型。
- 最后的 `else:`：Python 里，`for` 循环可以带一个 `else`，在循环**没有被 break、正常转完**时执行。转满 10 圈都没 break，说明模型一直没给最终答案，就打印"停止"。

就这么多。99 行里，真正的 Agent 逻辑就是这十几行。

## 三、跑起来

```bash
uv run day03/agent.py "这个项目有哪些接口？"
```

**应该看到**类似这样的输出。模型的输出带有随机性，同一个问题再跑，步骤可能不一样；只跑一次说明不了问题，这是第 7 天要讲评测的原因。第 1 轮 `list_files` 列出来的，就是 `sample_repo` 这一层：

![sample_repo 目录](images/sample-repo.png)

```
[第 1 轮] list_files({})
[第 2 轮] list_files({"path": "tinynotes"})
[第 2 轮] read_file({"path": "README.md"})
[第 3 轮] read_file({"path": "tinynotes/server.py"})
[第 3 轮] list_files({"path": "docs"})
[第 4 轮] read_file({"path": "docs/api.md"})
[第 4 轮] read_file({"path": "tinynotes/storage.py"})
看完了 `tinynotes/server.py` 和 `docs/api.md`，这个项目是一个基于标准库 `http.server` 的小笔记服务，一共 **6 个 HTTP 接口**（全部返回 JSON，UTF-8）：

| 方法 | 路径 | 作用 | 说明 |
|---|---|---|---|
| GET | `/health` | 健康检查 | 返回 `{"status":"ok","version":...}` |
……
- 需要说明的是，`server.py` 我只读到 `_int_param` 那一行（单次读取上限 4000 字符），`_read_json_body` / `_validate_note` 的具体校验细节……我没有看完整……
```

看轮号：`[第 2 轮]` 有两行，第 3、4 轮也是。模型一次回复里要了两个工具，程序各打印一行、依次执行，轮号不变。

我们没有告诉它先看什么、再看什么。每一步读哪个文件，都是模型看了上一步的结果自己决定的：这一层既有 `README.md` 又有 `tinynotes/`，它就两个一起要；README 里写着接口在 `tinynotes/server.py`，它再去读那个文件。这就是第 1 天说的：步骤由模型决定的，才叫 Agent。

留意回答的最后一条：它老实说了 `server.py` 只读到一半，因为 `read_file` 最多只返回 4000 个字符。这是明天要解决的问题。

再试几个问题：

```bash
uv run day03/agent.py "这个项目怎么跑测试？"
uv run day03/agent.py "数据存在哪里？用的什么数据库？"
```

你可以看到他去寻找和阅读了不同的文件。

想让它看你自己的项目：

```bash
REPO=/你的项目路径 uv run day03/agent.py "这个项目是做什么的？"
```

Windows 的 PowerShell 不支持这种写法，要先设置再运行：

```powershell
$env:REPO="D:\你的项目路径"
uv run day03/agent.py "这个项目是做什么的？"
```

## 四、三个停止条件

循环最怕停不下来。这个 Agent 有两个停止条件，后面还会加第三个：

![循环的三个停止条件：模型不要工具了是正常结束；轮数和预算上限是兜底](images/stop-conditions.png)

| 停止条件 | 什么时候发生 | 是正常结束吗 |
|---|---|---|
| 模型不再要工具 | 模型觉得可以回答了 | 是，它说的话就是答案 |
| 到了轮数上限 | 转满 `MAX_STEPS` 圈 | 不是，是兜底 |
| 预算用完 | token、时间、钱到了上限 | 不是，是兜底（第 12 天的上线清单里讲） |

工具调用陷入死循环怎么办？除了轮数上限，还可以检测"连续几次调用同一个工具、参数也一样"，发现了就提醒模型换个做法，或者直接停下来。

## 五、故意弄坏三次

把代码弄坏，看它怎么坏，是理解它最快的办法。**每次改完，记得改回来再做下一个。**

### 第一次：不把模型的回复记进对话

找到循环里这一行，在前面加一个 `#` 把它注释掉：

```python
    # messages.append(assistant_message(msg))
```

再运行：

```bash
uv run day03/agent.py "这个项目有哪些接口？"
```

**你会看到**：第一轮能跑，到第二次请求时报错，状态码 400，大意是"tool 消息前面必须有带 tool_calls 的 assistant 消息"。

这就是昨天说的那条规矩：模型得先"说过"它要调工具，你才能把工具结果交给它。你把它说的话丢了，接口就对不上了。

### 第二次：工具出错时让程序直接崩

把 `try:` 和 `except` 那三行去掉，只留中间调用函数的那一行（注意缩进对齐）。然后问一个容易让模型猜错路径的问题：

```bash
uv run day03/agent.py "看看 src/main.py 里写了什么"
```

项目里根本没有这个文件。

**你会看到**：程序当场崩溃，打印一大段红色的 `FileNotFoundError`。

改回来再跑一次，**你会看到**：模型收到"出错：No such file or directory"以后，去 `list_files` 看了看目录，然后告诉你没有这个文件，或者找到了真正的入口文件。

**工具出错是常态，不是例外。** 把错误交还给模型，它多半能自己改正。

### 第三次：去掉轮数上限

把 `for step in range(1, MAX_STEPS + 1):` 改成 `while True:`，再在循环前面加一行 `step = 0`、循环里第一行加 `step += 1`。然后问一个项目里找不到答案的问题：

```bash
uv run day03/agent.py "项目作者的邮箱是多少？"
```

**你可能会看到**：有的模型查几次就说找不到；有的会把每个文件都翻一遍，再翻一遍。按 `Ctrl + C` 可以强行停止。

你没法保证模型自己会停，而每多转一圈，都是钱。**循环一定要有上限。**

## 六、它还差在哪

试试这个问题：

```bash
uv run day03/agent.py "笔记太长时，接口返回什么状态码？"
```

答案在 `docs/api.md` 的最后：错误码表里写着 422。可这份文档有 4400 多个字，`read_file` 只给前 4000 个，后面的被悄悄截掉了，模型也不知道后面还有。

**你可能会看到**：它说文档里没写，或者根据常见的做法猜一个 400。

这不是模型笨，是工具不好用。明天专门讲工具设计。

## 今天记住三件事

1. Agent 的骨架就是一个循环：调模型，执行它要的工具，把结果交还给它，再调模型，直到它不再要工具。
2. 工具出错别让程序崩。把错误写成模型能看懂的话交还给它，它会自己换个做法。
3. 循环一定要有上限；工具能碰到什么，要由代码限定。

## 练习

1. 每一轮打印 `resp.usage.prompt_tokens`，看输入 token 怎么一轮轮涨上去。
   提示：在 `msg = resp.choices[0].message` 下面加一行 `print(resp.usage.prompt_tokens)`。
2. 问一个要读五个以上文件才能回答的问题，看它从第几轮开始乱：重复读同一个文件、没看就猜，或者用完了轮数。

参考答案和代码在 [`tests/`](tests/) 目录，先自己做一遍再看。

## 明天

工具设计：Agent 好不好用，一半看工具。顺便用 MCP 把工具做成服务，DeepSeek Harness 可以直接连上来用。

## 参考

- Yao 等人，ReAct: Synergizing Reasoning and Acting in Language Models：[https://arxiv.org/abs/2210.03629](https://arxiv.org/abs/2210.03629)
- Thorsten Ball，How to Build an Agent：[https://ampcode.com/notes/how-to-build-an-agent](https://ampcode.com/notes/how-to-build-an-agent)
- learn-claude-code 第 1 课 Agent Loop：[https://github.com/shareAI-lab/learn-claude-code](https://github.com/shareAI-lab/learn-claude-code)
