"""第 5 天的补充：完成判定。模型说"做完了"不算数，程序自己跑一遍测试，过了才算。

没过，就把测试结果交回给模型，让它接着干；最多给 MAX_CHECKS 次机会，还不过就停下来，交给人。
运行：uv run day05/goal.py "tests 里有个测试过不了，找到原因修好"
看它怎么拦下"没做完"：APPROVE=no uv run day05/goal.py "tests 里有个测试过不了，找到原因修好"
"""

import os
import subprocess
import sys
from pathlib import Path

# 复用第 5 天的 agent.py 和 tools.py
import agent
import tools

MAX_CHECKS = 3


def tests_pass() -> tuple[bool, str]:
    """程序自己跑测试：不经过模型，也不用审批，因为这是检查，不是动手。"""
    cmd = [sys.executable, "-m", "unittest", "discover", "-s", "tests"]
    proc = subprocess.run(
        cmd, cwd=tools.ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120
    )
    return proc.returncode == 0, (proc.stdout + proc.stderr).strip()[-1500:]


def run_until_done(question: str) -> str:
    messages = [{"role": "system", "content": agent.SYSTEM}, {"role": "user", "content": question}]
    for check in range(1, MAX_CHECKS + 1):
        answer = agent.run_loop(messages)  # 从已有的 messages 接着跑，直到模型停下来
        ok, output = tests_pass()
        if ok:
            return f"{answer}\n\n[完成判定] 程序自己跑了一遍测试：全部通过。"
        print(f"\n[完成判定] 第 {check} 次：模型停下来了，但测试没过，把结果交回给它。\n")
        feedback = f"你停下来了，但测试还没过：\n{output}\n\n接着修，修好再跑测试确认。修不了的话，说明卡在哪里。"
        messages.append({"role": "user", "content": feedback})
    return f"[完成判定] 检查了 {MAX_CHECKS} 次，测试还是没过，停下来交给人。模型最后说：\n{answer}"


if __name__ == "__main__":
    tools.set_root(os.environ.get("REPO") or Path(__file__).resolve().parent.parent / "sample_repo")
    print(run_until_done(" ".join(sys.argv[1:]) or input("问题：")))
