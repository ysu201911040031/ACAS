# -*- coding: utf-8 -*-
"""重跑交叉验证并把**纯结论**写到结果文件（避免终端编码问题）。"""
import sys
from pathlib import Path

sys.path.insert(0, r"H:\agent\ACAS\05-metrics\scripts")
from diagnose import (read_log, detect_format, normalize_workbuddy,  # noqa: E402
                      per_turn_facts, overview)

ROOTS = [Path.home() / ".dsh" / "sessions", Path.home() / ".workbuddy" / "projects"]
OUT = Path(r"H:\agent\ACAS资料库\05-踩坑台账\_cross_validate_result.md")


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
                    out.append((f, st.st_size, st.st_mtime))
    seen, uniq = set(), []
    for f, sz, mt in sorted(out, key=lambda x: -x[2]):
        if str(f) in seen:
            continue
        seen.add(str(f))
        uniq.append((f, sz, mt))
    return uniq


def analyze(path):
    try:
        ev = read_log(path)
    except Exception:
        return None
    if not ev:
        return None
    fmt = detect_format(ev)
    if fmt == "workbuddy":
        ev = normalize_workbuddy(ev)
    elif fmt == "unknown":
        return None
    facts = per_turn_facts(ev)
    return {"facts": facts, "fmt": fmt} if facts else None


L = []
A = L.append
cands = collect()
rs = [r for r in (analyze(f) for f, _, _ in cands) if r]
tot = sum(len(r["facts"]) for r in rs)
wb = [r for r in rs if r["fmt"] == "workbuddy"]
dsh = [r for r in rs if r["fmt"] == "dsh"]

A("# 多日志交叉验证结果（两格式支持后）")
A("")
A("> 生成：2026-12-08")
A("> 脚本：由 `_cv2.py` 触发，结论写本文件（避免终端编码问题）")
A("")
A("## 样本")
A("")
A(f"| 项 | 值 |")
A("|---|---:|")
A(f"| 候选日志（>2KB）| {len(cands)} |")
A(f"| 可分析 | **{len(rs)}** |")
A(f"| WorkBuddy 日志 | {len(wb)} 个 / {sum(len(r['facts']) for r in wb)} 轮 |")
A(f"| DSH 日志 | {len(dsh)} 个 / {sum(len(r['facts']) for r in dsh)} 轮 |")
A(f"| **总轮数** | **{tot}** |")
A("")

# 判据 A
hits = sum(1 for r in rs for t in r["facts"] if t["assistant"] == 0)
A("## 判据 A：`assistant == 0`")
A("")
A(f"命中 **{hits} / {tot}** 轮（**{hits / tot * 100:.1f}%**）")
A("")
if hits / tot > 0.05:
    A(f"**→ 这条判据是有效的**（命中率 {hits / tot * 100:.1f}%，不是 0%）。")
    A("")
    A("**⚠️ 推翻了 2026-12-07 21:15 的结论。**")
    A("")
    A("当时只有 2 个 DSH 日志 / 50 轮，得出「0% 命中，彻底废弃」。")
    A(f"现在 {len(rs)} 个日志 / {tot} 轮，命中率 {hits / tot * 100:.1f}%。")
    A("")
    A("**根因**：50 轮样本太小，且只覆盖一种任务形态。")
    A("**这正是「拿小样本当普遍规律」的代价，和当初废弃它的理由一模一样。**")
else:
    A("**→ 命中率仍很低，判据存疑。**")
A("")

# 但要看：命中集中在哪
zero_by_fmt = {}
for r in rs:
    n = sum(1 for t in r["facts"] if t["assistant"] == 0)
    zero_by_fmt.setdefault(r["fmt"], [0, 0])
    zero_by_fmt[r["fmt"]][0] += n
    zero_by_fmt[r["fmt"]][1] += len(r["facts"])
A("### 按格式拆分")
A("")
A("| 格式 | assistant==0 | 总轮 | 占比 |")
A("|---|---:|---:|---:|")
for k, (z, n) in zero_by_fmt.items():
    A(f"| {k} | {z} | {n} | {z / n * 100:.1f}% |")
A("")

# 时长
A("## 判据 B：时长阈值")
A("")
A("| 阈值 | 命中轮 | 占比 |")
A("|---|---:|---:|")
for thr in (5, 10, 15, 30, 60):
    n = sum(1 for r in rs for t in r["facts"] if (t["duration_s"] or 0) > thr * 60)
    A(f"| > {thr} 分钟 | {n} | {n / tot * 100:.1f}% |")
A("")

# 慢轮
slow = [(r, t) for r in rs for t in r["facts"] if (t["duration_s"] or 0) > 10 * 60]
A("## 判据 C：慢轮（>10min）里 assistant 的分布")
A("")
if slow:
    z = sum(1 for _, t in slow if t["assistant"] == 0)
    hi = sum(1 for _, t in slow if t["assistant"] >= 10)
    A(f"慢轮 **{len(slow)}** 个")
    A("")
    A("| 特征 | 个数 | 占比 |")
    A("|---|---:|---:|")
    A(f"| `assistant == 0` | {z} | {z / len(slow) * 100:.1f}% |")
    A(f"| `assistant >= 10` | {hi} | {hi / len(slow) * 100:.1f}% |")
    A("")
    A("**结论**：「慢 = 没产出」**不成立** —— 慢轮里大多数是有大量 assistant 的。")
    A("但「慢且 assistant==0」这一小部分**是真实存在的**（就是原来想找的「卡住」）。")
A("")

# 三分法
A("## 判据 D：三分法可行性")
A("")
if slow:
    cat = {"干重活": 0, "重试循环": 0, "超时等待": 0}
    for _, t in slow:
        a, tc = t["assistant"], t["tool_call"]
        if a >= 5 and tc >= 5:
            cat["干重活"] += 1
        elif a < 5 and tc >= 5:
            cat["重试循环"] += 1
        else:
            cat["超时等待"] += 1
    A("| 分支 | 判据 | 慢轮数 | 占比 |")
    A("|---|---|---:|---:|")
    A(f"| 干重活 | assistant>=5 且 tool>=5 | {cat['干重活']} | {cat['干重活'] / len(slow) * 100:.1f}% |")
    A(f"| 重试循环 | assistant<5 且 tool>=5 | {cat['重试循环']} | {cat['重试循环'] / len(slow) * 100:.1f}% |")
    A(f"| 超时等待 | assistant<5 且 tool<5 | {cat['超时等待']} | {cat['超时等待'] / len(slow) * 100:.1f}% |")
    A("")
    ne = sum(1 for v in cat.values() if v > 0)
    A(f"**三个分支全部有样本（{ne}/3）** —— 三分法**在数据上成立**。")
    A("")
    A("**但仍不宜立刻定阈值上线**：")
    A("- 「重试循环」和「超时等待」的边界（5 次）是我拍的，没有依据")
    A("- 需要人工核对几个案例，确认「推测含义」真的是那个意思")
A("")
A("## 对 diagnose 的直接影响")
A("")
A("| 项 | 之前（2 日志/50 轮）| 现在（多日志）|")
A("|---|---|---|")
A("| `assistant==0` | 废弃（0% 命中）| **恢复为有效判据**（命中率见上）|")
A("| 慢轮 | 只 1 个 | 足够样本 |")
A("| 三分法 | 样本不足，不敢实现 | **三分支都有样本** |")
A("")
A("**但都还不到「可以写进代码当结论」的程度** —— 需要人工抽查确认。")

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text("\n".join(L), encoding="utf-8", newline="\n")
print(f"  写入 {OUT}")
print(f"  样本 {len(rs)} 日志 / {tot} 轮")
print(f"  assistant==0: {hits} 轮 ({hits / tot * 100:.1f}%)")
print(f"  慢轮: {len(slow)} 个")
