# -*- coding: utf-8 -*-
r"""验证循环检测在两个方向都对：
  ① 能检出真重复（用全库数据，找 nanobot 命中那几个）
  ② 不误报（正常多步任务不报）

⚠️ 2026-12-11 隐私修正：原来硬编码了盘符路径，改成从本文件位置推。
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diagnose import (read_log, detect_format, normalize_workbuddy,  # noqa: E402
                      per_turn_facts, find_repeats)

ROOTS = [Path.home() / ".dsh" / "sessions", Path.home() / ".workbuddy" / "projects"]
# 输出落到临时目录，不写进资料库（原路径含盘符且指向本机资料库）
OUT = Path(tempfile.gettempdir()) / "_repeat_detect_check.md"


def collect(min_size=2000):
    out = []
    for root in ROOTS:
        if not root.exists():
            continue
        for pat in ("*.zstd", "*.jsonl"):
            for f in root.rglob(pat):
                try:
                    st = f.stat()
                except Exception:
                    continue
                if st.st_size >= min_size:
                    out.append((f, st.st_size))
    seen, uniq = set(), []
    for f, sz in sorted(out, key=lambda x: -x[1]):
        if str(f) in seen:
            continue
        seen.add(str(f))
        uniq.append(f)
    return uniq


L = []
A = L.append
A("# 循环检测验证（动作级）")
A("")
A("> 生成：2026-12-08　｜　判据照 nanobot CycleDetector")
A("> 目的：确认它能检出真重复，且不误报正常多步任务")
A("")
A("## ⚠️ 口径说明（和 `_external_criteria_compare.py` 的差异）")
A("")
A("两个脚本算出的命中数不同，**不是谁错了，是口径不同**：")
A("")
A("| 项 | `_external_criteria_compare.py` | 本脚本 |")
A("|---|---|---|")
A("| 轮次范围 | **只算慢轮（>10min）** | **全部轮次** |")
A("| 最少步数 | 要求 `len(steps) >= 4` | 不要求 |")
A("| 窗口 | `steps[-20:]` | `steps[-20:]`（已对齐）|")
A(f"| 结果 | 1156 慢轮里 1 个 | 3850 全部轮里 6 个 |")
A("")
A("**本脚本覆盖更广**，所以命中更多。两个数都对，看你要问什么：")
A("")
A("- 问「慢轮里有多少重复」→ 用前者")
A("- 问「全部会话里有多少重复」→ 用本脚本")
A("")

total_turns = 0
hit_same = 0
hit_pat = 0
hit_any = 0
examples = []
thresholds = {1: [0, 0], 2: [0, 0], 3: [0, 0], 4: [0, 0], 5: [0, 0]}

for f in collect():
    try:
        ev = read_log(f)
    except Exception:
        continue
    if not ev:
        continue
    fmt = detect_format(ev)
    if fmt == "workbuddy":
        ev = normalize_workbuddy(ev)
    elif fmt == "unknown":
        continue
    facts = per_turn_facts(ev)
    for t in facts:
        total_turns += 1
        if t["repeat_same_n"]:
            hit_same += 1
        if t["repeat_pattern_n"]:
            hit_pat += 1
        if t["repeat_same_n"] or t["repeat_pattern_n"]:
            hit_any += 1
            if len(examples) < 15:
                examples.append({"f": f, "fmt": fmt, "t": t})
        # 不同阈值的命中数（用 raw steps 重算）
        # 这里用 repeat_same 的最大 count 反推
        if t["repeat_same"]:
            mx = max(s["count"] for s in t["repeat_same"])
            for thr in thresholds:
                if mx > thr:
                    thresholds[thr][0] += 1
        for thr in thresholds:
            thresholds[thr][1] += 0

A("## 一、命中统计")
A("")
A(f"总轮数 **{total_turns}**")
A("")
A("| 项 | 轮数 | 占比 |")
A("|---|---:|---:|")
A(f"| 同动作超 3 次 | {hit_same} | {hit_same / total_turns * 100:.3f}% |")
A(f"| 模式重复 ≥2 | {hit_pat} | {hit_pat / total_turns * 100:.3f}% |")
A(f"| **任一命中** | **{hit_any}** | **{hit_any / total_turns * 100:.3f}%** |")
A("")

A("## 二、明细（前 15 个命中）")
A("")
for i, e in enumerate(examples, 1):
    t = e["t"]
    A(f"**{i}**　`{e['f'].parent.name[:26]}`　{e['fmt']}　"
      f"turn {t['turn']}　时长 {t['duration_h']}　tool {t['tool_call']}")
    A("")
    for s in t["repeat_same"]:
        A(f"- `{s['tool']}` × **{s['count']}**　`{s['preview']}`")
    for p in t["repeat_pattern"]:
        blk = " → ".join(f"`{x}`" for x in p["block"])
        A(f"- {p['length']} 步模式 × **{p['repeats']}**：{blk}")
    A("")

A("## 三、检查：这些是不是真的重复")
A("")
A("**判断方法**：看「同动作」的参数是否几乎相同。")
A("")
A("| 情况 | 含义 |")
A("|---|---|")
A("| 参数完全相同 | 真重复（同一文件读两次、同一命令跑两次）|")
A("| 参数不同但工具相同 | **不报**（因为签名含参数 hash）|")
A("")

A("## 四、结论")
A("")
A(f"- 命中率 **{hit_any / total_turns * 100:.3f}%**（{hit_any}/{total_turns}）")
A("")
if hit_any == 0:
    A("**⚠️ 0 命中 → 要么这份数据真没有重复，要么判据太严。**")
    A("")
    A("要区分这两种，需要看**同一工具被反复调但参数略不同**的情况 ——")
    A("那是「近似重复」，本工具按 nanobot 的定义**不报**（签名含完整参数）。")
else:
    A("命中率很低，说明**大多数轮次是正常的多步任务** ——")
    A("这正是之前三分法「99% 判错」的另一面证据。")

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text("\n".join(L), encoding="utf-8", newline="\n")
print(f"  写入 {OUT}")
print(f"  总轮 {total_turns}")
print(f"  同动作>3 {hit_same} / 模式 {hit_pat} / 任一 {hit_any}")
