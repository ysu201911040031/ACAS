# -*- coding: utf-8 -*-
"""为「三分法」的人工核对准备材料（只读）。

目的：让「重试循环」和「超时等待」这两个分支可以被人判断真假。

输出不是统计表，而是**能看懂在干什么的样本**：
  · 重试循环候选：列工具名、参数摘要、连续重复次数
  · 超时等待候选：列最后一条事件是什么、卡在哪
"""
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, r"H:\agent\ACAS\05-metrics\scripts")
from diagnose import (read_log, detect_format, normalize_workbuddy,  # noqa: E402
                      per_turn_facts)

ROOTS = [Path.home() / ".dsh" / "sessions", Path.home() / ".workbuddy" / "projects"]
OUT = Path(r"H:\agent\ACAS资料库\05-踩坑台账\_three_way_manual_review.md")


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


def tool_summary(events, lo, hi, limit=8):
    """一轮里调了哪些工具、各几次、参数长什么样。"""
    per_tool = Counter()
    args_sample = {}
    for e in events[lo:hi]:
        if e.get("type") != "tool/call":
            continue
        d = e.get("data") or {}
        name = d.get("name") or "?"
        per_tool[name] += 1
        if name not in args_sample:
            a = str(d.get("arguments") or "")
            args_sample[name] = a[:100].replace("\n", " ")
    return per_tool, args_sample


def main():
    L = []
    A = L.append
    A("# 三分法人工核对材料")
    A("")
    A("> 生成：2026-12-08　｜　只读，不改任何日志")
    A("> 目的：让人判断「重试循环」「超时等待」这两个分支的**推测含义**对不对")
    A("")

    slow_rows = []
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
            if (t["duration_s"] or 0) > 10 * 60:
                slow_rows.append({"file": f, "fmt": fmt, "t": t, "ev": ev})

    # 分类
    dense, retry, wait = [], [], []
    for r in slow_rows:
        a, tc = r["t"]["assistant"], r["t"]["tool_call"]
        if a >= 5 and tc >= 5:
            dense.append(r)
        elif a < 5 and tc >= 5:
            retry.append(r)
        else:
            wait.append(r)

    A(f"慢轮（>10min）共 **{len(slow_rows)}** 个：")
    A("")
    A("| 分支 | 判据 | 个数 |")
    A("|---|---|---:|")
    A(f"| 干重活 | assistant>=5 且 tool>=5 | {len(dense)} |")
    A(f"| 重试循环 | assistant<5 且 tool>=5 | {len(retry)} |")
    A(f"| 超时等待 | assistant<5 且 tool<5 | {len(wait)} |")
    A("")

    # ── 重试循环：按工具分布
    A("---")
    A("")
    A("## 一、重试循环候选（%d 个）" % len(retry))
    A("")
    A("### 1.1 工具分布（这些轮里总共调了什么）")
    A("")
    all_tools = Counter()
    for r in retry:
        lo, hi = r["t"]["seq_min"], r["t"]["seq_max"] + 1
        pt, _ = tool_summary(r["ev"], lo, hi)
        all_tools.update(pt)
    A("| 工具 | 总调用次数 | 出现在几个轮次 |")
    A("|---|---:|---:|")
    appears = Counter()
    for r in retry:
        lo, hi = r["t"]["seq_min"], r["t"]["seq_max"] + 1
        pt, _ = tool_summary(r["ev"], lo, hi)
        for k in pt:
            appears[k] += 1
    for k, v in all_tools.most_common(15):
        A(f"| `{k}` | {v} | {appears[k]} |")
    A("")

    A("### 1.2 前 15 个案例明细")
    A("")
    for i, r in enumerate(retry[:15], 1):
        t = r["t"]
        lo, hi = t["seq_min"], t["seq_max"] + 1
        pt, args = tool_summary(r["ev"], lo, hi)
        A(f"**案例 {i}**　格式 `{r['fmt']}`　轮 {t['turn']}　"
          f"seq {lo}..{hi - 1}　时长 {t['duration_h']}")
        A("")
        A(f"- assistant {t['assistant']}　tool {t['tool_call']}　"
          f"reasoning {t['reasoning']}　文件 {t['files_n']}")
        top = "，".join(f"`{k}`×{v}" for k, v in pt.most_common(5))
        A(f"- 工具：{top}")
        for k, v in list(pt.most_common(3)):
            A(f"- `{k}` 参数样例：`{args[k]}`")
        A("")

    # ── 超时等待
    A("---")
    A("")
    A("## 二、超时等待候选（%d 个）" % len(wait))
    A("")
    A("### 2.1 时长分布")
    A("")
    buckets = {"10-15min": 0, "15-30min": 0, "30-60min": 0, ">60min": 0}
    for r in wait:
        s = r["t"]["duration_s"] or 0
        if s < 15 * 60:
            buckets["10-15min"] += 1
        elif s < 30 * 60:
            buckets["15-30min"] += 1
        elif s < 60 * 60:
            buckets["30-60min"] += 1
        else:
            buckets[">60min"] += 1
    A("| 时长 | 个数 |")
    A("|---|---:|")
    for k, v in buckets.items():
        A(f"| {k} | {v} |")
    A("")

    A("### 2.2 前 15 个案例明细")
    A("")
    for i, r in enumerate(wait[:15], 1):
        t = r["t"]
        lo, hi = t["seq_min"], t["seq_max"] + 1
        pt, args = tool_summary(r["ev"], lo, hi)
        A(f"**案例 {i}**　格式 `{r['fmt']}`　轮 {t['turn']}　"
          f"seq {lo}..{hi - 1}　时长 **{t['duration_h']}**")
        A("")
        A(f"- assistant {t['assistant']}　tool {t['tool_call']}　"
          f"reasoning {t['reasoning']}　文件 {t['files_n']}")
        if pt:
            A(f"- 工具：{'，'.join(f'`{k}`×{v}' for k, v in pt.most_common(5))}")
        else:
            A("- **零工具调用**")
        # 最后一条事件是什么
        seg = r["ev"][lo:hi]
        if seg:
            last = seg[-1]
            A(f"- 最后一条事件：`{last.get('type')}`")
        A("")

    # ── 关键：这 64 个「超时等待」到底是什么
    A("---")
    A("")
    A("## 三、判断这几个分支要看什么（给我的提示）")
    A("")
    A("| 分支 | 如果是真的 | 如果是假的（我猜错）|")
    A("|---|---|---|")
    A("| 重试循环 | 会看到**同一个工具**被反复调、参数几乎相同 | "
      "会看到**多个不同工具**轮流上（那是正常多步任务）|")
    A("| 超时等待 | 会看到**零工具、零 assistant**，纯空转 | "
      "会看到有 tool/assistant 只是数字小（那是我阈值设错）|")
    A("")
    A("**注意**：判据 `assistant<5 且 tool<5` 只看「数量少」，"
      "**没看「是否重复同一动作」**。")
    A("")
    A("如果「重试循环」的样本里工具是**多种不同**的，那这个名字就是错的 ——")
    A("它实际是「**动作少但正常**」，不是「重试」。")
    A("")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(L), encoding="utf-8", newline="\n")
    print(f"  写入 {OUT}")
    print(f"  慢轮 {len(slow_rows)}：干重活 {len(dense)} / 重试 {len(retry)} / 等待 {len(wait)}")


if __name__ == "__main__":
    main()
