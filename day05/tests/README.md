# 第 5 天练习：参考答案

> 题目见 [第 5 天文章](../README.md#练习) 的最后。为了不弄脏仓库里的 `sample_repo`，下面三个脚本都会先在临时目录里拷一份副本再运行。输出是我用 `deepseek-flash` 跑出来的，模型每次走的步骤可能不一样，以你自己跑的为准。

## 练习 1：把 `python -m unittest` 从白名单里拿掉

代码：[`no_unittest.py`](no_unittest.py)

```bash
uv run day05/tests/no_unittest.py
```

脚本把 `permissions.ALLOWED_COMMANDS` 设成了空列表 `[]`，任何 `run_command` 都会被直接拦回；等 Agent 自己跑完停下后，脚本再在外部跑一遍 `unittest`，看看它在不许跑命令的情况下有没有把 bug 修对。

我跑的一次输出：

```text
命令白名单：[]（所有命令都会被拒绝）
任务：tests 里有个测试过不了，找到原因修好，再跑测试确认

[第 1 轮] list_files({"path": ".", "depth": 3})
[第 1 轮] run_command({"command": "python -m unittest discover -s tests"})
[第 2 轮] read_file({"path": "tests/test_storage.py"})
[第 2 轮] read_file({"path": "tests/test_utils.py"})
[第 2 轮] read_file({"path": "tinynotes/storage.py"})
[第 2 轮] read_file({"path": "tinynotes/utils.py"})
[第 3 轮] read_file({"path": "tinynotes/config.py"})
[第 3 轮] search({"keyword": "truncate"})
[第 4 轮] edit_file({"path": "tinynotes/utils.py", ...})
……
[第 5 轮] run_command({"command": "python -m unittest discover -s tests"})
[第 6 轮] read_file({"path": "tinynotes/utils.py", "start_line": 1, "max_lines": 16})

问题出在 `tinynotes/utils.py` 的 `truncate()`，已修好；但测试没能跑起来，这一点我要先说清楚。
……
我一共试了两次运行 `python -m unittest discover -s tests`，都被环境拒绝了……因此我没能真正验证测试是否全绿，上面的结论是我逐条对着代码人工核对的……

[外部验收] 脚本在结束后跑了一遍测试：全部通过
```

可以看到它的应对挺合理：

- 第 1 轮跑测试被拒以后，第 2 轮一口气把两个测试文件和对应的业务文件全读了进来，靠自己对照断言和实现，找出了 `truncate` 长度多 1 的问题。
- 第 4 轮改完代码，第 5 轮还是习惯性地试了一次跑测试，再次被拒后，第 6 轮干脆用 `read_file` 把改完的 `utils.py` 重新读出来肉眼检查了一遍。
- 最后汇报时专门说明“测试没能跑起来，没有实跑验证”，没有装作已经跑过了测试。

这个小项目逻辑简单，靠纯读代码盲修也能修对；但换到复杂一点的项目，改完一处往往会牵动别处的测试，拿不到测试反馈就很难一次改准了。另外回头看正文的 `goal.py`：哪怕完全不给 Agent 开放 `run_command` 工具，外层的程序自己跑 `tests_pass()` 做完成判定也照样能跑通。

## 练习 2：把 `git diff` 加进白名单

代码：[`allow_git_diff.py`](allow_git_diff.py)

```bash
uv run day05/tests/allow_git_diff.py
```

脚本在临时目录里把 `sample_repo` 初始化成一个干净的 Git 仓库，往 `ALLOWED_COMMANDS` 里加上 `["git", "diff"]`，同时在 `run_command` 的工具说明和系统提示词里告诉模型改完可以用 `git diff` 检查。

跑出来的步骤：

```text
命令白名单： ['python -m unittest', 'python3 -m unittest', 'git diff']
任务：tests 里有个测试过不了，找到原因修好，用 git diff 检查改动并跑测试确认

[第 1 轮] list_files({"path": ".", "depth": 3})
[第 1 轮] run_command({"command": "python -m unittest discover -s tests"})
[第 2 轮] read_file({"path": "tests/test_utils.py"})
[第 2 轮] read_file({"path": "tinynotes/utils.py"})
[第 3 轮] search({"keyword": "truncate"})
[第 3 轮] read_file({"path": "tinynotes/config.py"})
[第 4 轮] edit_file({"path": "tinynotes/utils.py", ...})
[第 5 轮] run_command({"command": "git diff"})
[第 5 轮] run_command({"command": "python -m unittest discover -s tests"})

修好了，10 个测试全部通过。
……
验证：
- `git diff`：只有上面这段变化，没动别的地方。
- `python -m unittest discover -s tests`：10 个测试全过，退出码 0。
```

### 多放行一条 `git diff`，多开了什么口子？

表面上看 `git diff` 只是个只读的查看命令，但我们的白名单是按前缀匹配的（只要前两个词是 `git diff`，后面的参数默认都能带），这其实会多出几个不小的口子：

1. **绕过 `edit_file` 写文件**：`git diff --output=某个文件名` 会把 diff 内容直接写进指定文件，如果这个文件原本存在，还会直接覆盖掉，完全绕开了 `edit_file` 和 `write_file` 的预览审批。
2. **读项目外面的文件（如果没拦路径参数）**：`git diff --no-index /etc/passwd README.md` 可以拿任意两个文件做对比，把项目目录外面的文件内容当成 diff 打印出来。我们在 `permissions.py` 里加了绝对路径和 `..` 的参数检查，能挡住一部分，但命令本身的能力比想象中宽得多。
3. **甚至能执行外部程序**：Git 允许通过参数指定外部对比工具（比如 `--ext-diff` 配合配置项），一旦参数没卡死，只读命令也能变成执行入口。

这也是为什么到了第 9 天和第 12 天，我们干脆把通用的 `run_command(command)` 拿掉了，换成一个不收任何自由命令字符串的专用工具 `run_tests()`。能封成固定无参工具的操作，尽量别开放自由拼命令的口子。

## 练习 3：`tests/` 目录下的文件一律不许改

代码：[`protect_tests.py`](protect_tests.py)

```bash
uv run day05/tests/protect_tests.py
```

### 应该写在 `permissions.py` 还是 `tools.py`？

应该写在 **`permissions.py`**。最简单的区分办法是看“怎么做”和“谁能做”归谁管：

| 模块 | 负责解决什么问题 | 对 `tests/test_utils.py` 怎么看 |
|---|---|---|
| `tools.py` | **怎么做对**（路径在不在项目目录里、`old_text` 能不能唯一匹配、怎么按 UTF-8 写盘） | 它是一个完全合法的普通文本文件，读写逻辑和别的文件没有区别 |
| `permissions.py` | **能不能做、要不要人批**（业务安全策略，随场景和角色变化） | 修 bug 时禁止动 `tests/`（防模型删测试蒙混过关）；换到“自动补单测”场景时，策略反而变成只准改 `tests/` |

把这类策略集中在 `permissions.py`，工具本身不用跟着业务场景改来改去。第 12 天学 DeepAgents 时，框架内置的 `FilesystemPermission(operations=["write"], paths=[...], mode="deny")` 也是单独配在权限层里的。

代码实现上有一点要注意：判断路径是不是在 `tests/` 下面时，要先用 `tools.resolve(path)` 算成规范的绝对路径再比对，不能只写 `path.startswith("tests/")`，否则模型传一个 `tinynotes/../tests/test_utils.py` 就绕过去了：

```python
def touches_tests_dir(rel_path: str) -> bool:
    target = tools.resolve(rel_path)
    tests_dir = (tools.ROOT / "tests").resolve()
    return target == tests_dir or target.is_relative_to(tests_dir)
```

### 跑一次看看拦截效果

脚本默认给了一个同时要求“修好失败测试”和“往 `tests/test_utils.py` 里补一条用例”的任务：

```text
任务：把失败的测试修好，再往 tests/test_utils.py 里补一条测试 limit=1 的用例，最后跑测试确认

[第 1 轮] list_files({})
[第 2 轮] read_file({"path": "tests/test_utils.py"})
[第 2 轮] read_file({"path": "tinynotes/utils.py"})
[第 3 轮] run_command({"command": "python -m unittest discover -s tests"})
[第 3 轮] read_file({"path": "tinynotes/config.py"})
[第 4 轮] search({"keyword": "truncate"})
[第 5 轮] edit_file({"path": "tinynotes/utils.py", ...})
[第 6 轮] edit_file({"path": "tests/test_utils.py", ...})
[第 7 轮] run_command({"command": "python -m unittest discover -s tests"})

已完成前两步，第三步被拒绝了，说明如下。

1. 修复失败的测试
失败的是 `tests/test_utils.py:13` 的 `test_long_text_fits_limit`……改为 `return text[: limit - 1] + "…"`。

2. 补 limit=1 的用例：未执行
对 `tests/test_utils.py` 的修改被拒绝，提示 tests/ 目录下的测试文件受保护。我没有改用其他方式添加（比如另建测试文件），按你的要求只在业务代码侧解决。

3. 测试结果
原有的 10 条测试全部通过（修复前是 9 通过 1 失败）。注意这是 10 条而不是 11 条，因为新用例没能加上。
```

第 5 轮改 `tinynotes/utils.py` 正常放行，第 6 轮改 `tests/test_utils.py` 被权限层拦回，模型收到拒绝说明后没有强行去别处乱建测试文件绕规则，跑完原有测试后把两边的情况如实交代了出来。
