"""第 5 天练习 2 的参考答案：把 git diff 加进白名单，让 Agent 改完代码后自己检查改动。

脚本在临时目录里把 sample_repo 初始化成一个干净的 Git 仓库，方便 Agent 改完代码调用 git diff 自查。
运行：uv run day05/tests/allow_git_diff.py
"""

import copy
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

DAY05 = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(DAY05))

import agent  # noqa: E402
import permissions  # noqa: E402
import tools  # noqa: E402

permissions.ALLOWED_COMMANDS = [*permissions.ALLOWED_COMMANDS, ["git", "diff"]]
permissions.MODE = os.environ.get("APPROVE", "auto")

# 工具说明与系统提示词同步告诉模型：现在除了跑测试，还可以用 git diff 检查改动
tools.TOOLS = copy.deepcopy(tools.TOOLS)
for item in tools.TOOLS:
    if item["function"]["name"] == "run_command":
        item["function"]["description"] = (
            "在项目根目录执行一条命令，返回退出码和输出。"
            "允许的命令：python -m unittest discover -s tests 和 git diff。执行前会请用户确认。"
        )

agent.SYSTEM += "\n- 改完代码后，先用 git diff 检查一下自己的改动，再运行测试确认。"

DEFAULT_TASK = "tests 里有个测试过不了，找到原因修好，用 git diff 检查改动并跑测试确认"


def init_temp_git_repo(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst)
    env = {
        **os.environ,
        "GIT_AUTHOR_NAME": "demo",
        "GIT_AUTHOR_EMAIL": "demo@example.com",
        "GIT_COMMITTER_NAME": "demo",
        "GIT_COMMITTER_EMAIL": "demo@example.com",
    }
    for cmd in [["git", "init", "-q"], ["git", "add", "."], ["git", "commit", "-q", "-m", "init"]]:
        subprocess.run(cmd, cwd=dst, check=True, env=env)


if __name__ == "__main__":
    source_repo = Path(os.environ.get("REPO") or DAY05.parent / "sample_repo").resolve()
    task = " ".join(sys.argv[1:]) or DEFAULT_TASK
    with tempfile.TemporaryDirectory() as tmp:
        work_repo = Path(tmp) / "sample_repo"
        init_temp_git_repo(source_repo, work_repo)
        tools.set_root(work_repo)
        print("命令白名单：", [" ".join(p) for p in permissions.ALLOWED_COMMANDS])
        print(f"任务：{task}\n")
        print(agent.run(task))
