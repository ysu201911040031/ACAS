# -*- coding: utf-8 -*-
"""抽查那 176 个「assistant==0」的轮次，看它们到底是什么。

关键问题：这些轮次是「真的没产出」，还是「我的适配层没统计到」？
"""
import sys
from pathlib import Path

sys.path.insert(0, r"H:\agent\ACAS\05-metrics\scripts")
from diagnose import (read_log, detect_format, normalize_workbuddy,  # noqa: E402
                      per_turn_facts)

ROOTS = [Path.home() / ".dsh" / "sessions", Path.home() / ".workbuddy" / "projects"]
OUT = Path(r"H:\agent\ACAS资料库\05-踩坑台账\_zero_turns_sample.md")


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
A("# 抽查：`assistant == 0` 的轮次到底是什么")
A("")
A("> 目的：判断这 176 个命中是「真的没产出」还是「适配层没统计到」")
A("")

samples = []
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
        if t["assistant"] == 0:
            samples.append({"file": f, "fmt": fmt, "t": t})

A(f"共 **{len(samples)}** 个 `assistant==0` 的轮次")
A("")
A("## 特征分布")
A("")
A("| 特征 | 分类 |")
A("|---|---|")
only_user = sum(1 for s in samples
                if s["t"]["tool_call"] == 0 and s["t"]["reasoning"] == 0)
tool_only = sum(1 for s in samples
                if s["t"]["tool_call"] > 0 and s["t"]["reasoning"] == 0)
with_reason = sum(1 for s in samples if s["t"]["reasoning"] > 0)
A(f"| 只有用户消息（无 tool 无 reasoning）| {only_user} |")
A(f"| 只有 tool，无 reasoning | {tool_only} |")
A(f"| 有 reasoning 但无 assistant | {with_reason} |")
A("")
A("**「只有用户消息」= 用户刚提问，还没开始干活 → 这是正常现象，不是异常。**")
A("")
A("## 前 20 个样本明细")
A("")
A("| # | 格式 | 轮 | seq 范围 | tool | reasoning | 文件数 | 时长 |")
A("|---:|---|---:|---|---:|---:|---:|---|")
for i, s in enumerate(samples[:20], 1):
    t = s["t"]
    rng = f"{t['seq_min']}..{t['seq_max']}"
    A(f"| {i} | {s['fmt']} | {t['turn']} | {rng} | {t['tool_call']} | "
      f"{t['reasoning']} | {t['files_n']} | {t['duration_h']} |")
A("")
A("## 判定")
A("")
if only_user / len(samples) > 0.7:
    A(f"**{only_user / len(samples) * 100:.0f}% 是「只有用户消息」** —— "
      f"这些是**用户刚提问、模型还没回应**的轮次。")
    A("")
    A("**所以 `assistant == 0` 抓的不是「卡住」，是「刚开始」。**")
    A("")
    A("→ **这条判据的方向本身是错的**，\n"
      "  因为它无法区分「刚提问还没回」和「跑了很久什么都没产出」。")
    A("")
    A("**正确的判据应该是组合条件**：")
    A("```")
    A("疑似卡住 = assistant == 0")
    A("           AND 时长 > N 分钟      ← 排除「刚提问」")
    A("           AND tool_call == 0      ← 排除「一直在调工具」")
    A("```")
else:
    A(f"只有 {only_user / len(samples) * 100:.0f}% 是「只有用户消息」，需进一步看。")
    A("")
    A("→ 若大量是「有 tool 无 assistant」，那可能是**适配层漏统计**（WorkBuddy 的\n"
      "  某些 assistant 消息走了别的 type），需要查适配层。")

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text("\n".join(L), encoding="utf-8", newline="\n")
print(f"  写入 {OUT}")
print(f"  样本 {len(samples)}")
print(f"  只有用户消息 {only_user} / {len(samples)} ({only_user / max(1, len(samples)) * 100:.0f}%)")
print(f"  只有 tool     {tool_only}")
print(f"  有 reasoning  {with_reason}")
