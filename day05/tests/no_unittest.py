"""第 5 天练习 1 的参考答案：把 unittest 从命令白名单里拿掉，看 Agent 怎么应对。

为了不弄脏仓库里的 sample_repo，脚本在临时目录里拷一份副本运行，默认自动同意文件修改（白名单照常生效）。
结束时由脚本在外部跑一遍 unittest，检验 Agent 在"不许跑测试"的情况下有没有把 bug 盲修对。
运行：uv run day05/tests/no_unittest.py
      uv run day05/tests/no_unittest.py "你自己的任务"
"""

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

# 把命令白名单清空：任何 run_command 都会被 permissions.check 直接拦回
permissions.ALLOWED_COMMANDS = []
permissions.MODE = os.environ.get("APPROVE", "auto")

DEFAULT_TASK = "tests 里有个测试过不了，找到原因修好，再跑测试确认"

if __name__ == "__main__":
    source_repo = Path(os.environ.get("REPO") or DAY05.parent / "sample_repo").resolve()
    task = " ".join(sys.argv[1:]) or DEFAULT_TASK
    with tempfile.TemporaryDirectory() as tmp:
        work_repo = Path(tmp) / "sample_repo"
        shutil.copytree(source_repo, work_repo)
        tools.set_root(work_repo)
        print(f"命令白名单：{permissions.ALLOWED_COMMANDS}（所有命令都会被拒绝）")
        print(f"任务：{task}\n")
        print(agent.run(task))

        proc = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", "tests"],
            cwd=work_repo,
            capture_output=True,
            text=True,
        )
        status = "全部通过" if proc.returncode == 0 else f"仍有失败\n{proc.stderr.strip()}"
        print(f"\n[外部验收] 脚本在结束后跑了一遍测试：{status}")
