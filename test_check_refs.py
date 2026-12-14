# -*- coding: utf-8 -*-
r"""验证 check_refs.py 的命令名核查「能抓到真问题」——不只是不误报。

不误报只是必要条件；抓不到真问题 = 等于不存在。
所以造 4 个用例：
  ① 真·不存在的子命令（无任何语境掩护）      → 必须抓到
  ② 存在但改名过的（node-contract-draft）      → 必须抓到
  ③ 否定语境（"不许用 xxx"）                  → 必须跳过
  ④ 报错演示（下一行 invalid choice）          → 必须跳过
"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

R = Path(r"H:\agent\ACAS")
CR = R / "check_refs.py"
PY = sys.executable

# 造一个临时的"假文档"，扔到 features 下的临时目录里
tmpdir = R / "_tmp_cmdtest"
tmpdir.mkdir(exist_ok=True)
doc = tmpdir / "FEATURE.md"

CASES = [
    ("真·不存在（无掩护）",
     "跑 `orchestrate.py totally-fake-cmd` 就行。", True),
    ("改名过的旧命令",
     "第一步：`orchestrate.py node-contract-draft --paths a.py`", True),
    ("否定语境",
     "**不许用** `orchestrate.py another-fake-cmd`，那会炸。", False),
    ("报错演示",
     "$ orchestrate.py third-fake-cmd --help\n"
     "orchestrate: error: argument cmd: invalid choice: 'third-fake-cmd'", False),
]

try:
    results = []
    for name, body, should_catch in CASES:
        doc.write_text("# 测试\n\n" + body + "\n", encoding="utf-8")
        r = subprocess.run([PY, str(CR), "--cmd-only", str(doc)],
                           capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
        caught = r.returncode == 7
        ok = caught == should_catch
        results.append((name, should_catch, caught, ok))
        print(f"  {name:<20} 期望{'抓到' if should_catch else '跳过'}"
              f"  实际{'抓到' if caught else '跳过'}  "
              f"{'[OK]' if ok else '[FAIL]'}")

    okn = sum(1 for *_, ok in results if ok)
    print()
    print(f"  {okn}/{len(results)} 通过")
    raise SystemExit(0 if okn == len(results) else 7)

finally:
    if doc.exists():
        doc.unlink()
    if tmpdir.exists():
        shutil.rmtree(tmpdir, ignore_errors=True)
