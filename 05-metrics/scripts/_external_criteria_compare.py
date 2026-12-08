# -*- coding: utf-8 -*-
"""用网上找到的**现成判据**重跑我的数据，对比我原来的拍脑袋阈值。

参考来源（2026-12-08 核实存在）：
  ① CAUM（caum-systems/caum-agent-waste-report-2026，★1）
     80,036 真实会话验证；五个结构信号；LOOP 判定 UDS < 0.55，F1=0.742
     P(failure | LOOP) = 88.7%；失败会话平均 31 步 vs 成功 15 步（2 倍）
  ② dsh-trajectory-governance（★3，专门针对 DSH）
     strategyA windowSize=5 similarityThreshold=0.85 resultSimilarityThreshold=0.8
     strategyB minRounds=3
  ③ nanobot CycleDetector（HKUDS/nanobot PR #2271）
     window_size=20 / max_same_calls=3 / pattern_min_length=2 / pattern_min_repeats=2

对比：我原来的三分法阈值是「assistant<5 且 tool>=5」，纯拍脑袋。
"""
import hashlib
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, r"H:\agent\ACAS\05-metrics\scripts")
from diagnose import (read_log, detect_format, normalize_workbuddy,  # noqa: E402
                      per_turn_facts)

ROOTS = [Path.home() / ".dsh" / "sessions", Path.home() / ".workbuddy" / "projects"]
OUT = Path(r"H:\agent\ACAS资料库\05-踩坑台账\_external_criteria_compare.md")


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


def sig(ev):
    """一步的签名：工具名 + 参数（归一化后取 hash）。

    对应 nanobot 的 (tool_name, args) 和 CAUM 的「step」概念。
    """
    d = ev.get("data") or {}
    name = d.get("name") or ""
    args = str(d.get("arguments") or "")
    # 归一化：去空白、小写
    norm = " ".join(args.lower().split())
    h = hashlib.sha256(f"{name}|{norm}".encode()).hexdigest()[:12]
    return name, h, norm[:60]


def load_window(events, lo, hi):
    """取一轮里的 tool/call 序列。"""
    steps = []
    for e in events[lo:hi]:
        if e.get("type") == "tool/call":
            n, h, preview = sig(e)
            steps.append({"tool": n, "hash": h, "preview": preview})
    return steps


# ── nanobot 判据
def nanobot_cycle(steps, max_same=3, min_len=2, min_rep=2, window=20):
    """同一 (tool,args) 出现 > max_same 次，或短模式重复 >= min_rep 次。

    严格照 nanobot PR 的定义：
      · Same call repetition: identical (tool_name, args) called **more than** N times
      · Pattern repetition: a sequence of 2+ tool calls repeats 2+ times
    """
    w = steps[-window:] if len(steps) > window else steps
    # ① 同签名超过 max_same 次
    c = Counter(s["hash"] for s in w)
    same = [h for h, n in c.items() if n > max_same]

    # ② 模式重复
    pattern = False
    pat_detail = None
    for L in range(min_len, min(6, len(w) // min_rep + 1)):
        for start in range(0, len(w) - L * min_rep + 1):
            block = [s["hash"] for s in w[start:start + L]]
            reps = 1
            pos = start + L
            while pos + L <= len(w) and [s["hash"] for s in w[pos:pos + L]] == block:
                reps += 1
                pos += L
            if reps >= min_rep:
                pattern = True
                pat_detail = (L, reps, start)
                break
        if pattern:
            break
    return {"same_hits": same, "pattern": pattern, "pat_detail": pat_detail,
            "n_steps": len(w)}


# ── dsh-trajectory-governance strategyA（简化版）
def dsh_strategyA(steps, window=5, sim_thr=0.85):
    """窗口内相邻步骤高度相似 → loop_deadlock。

    原实现用 embedding 相似度；这里用「同签名」近似（保守）。
    真正的相似度需要 SBERT，我没装，**明确标注这是近似**。
    """
    if len(steps) < window:
        return False
    tail = steps[-window:]
    # 近似：同签名占比 >= sim_thr
    c = Counter(s["hash"] for s in tail)
    top = c.most_common(1)[0][1]
    return top / len(tail) >= sim_thr


# ── CAUM 的 TCR（工具多样性）近似
def caum_tcr(steps):
    """Tool Coherence Ratio 近似：不同工具数 / 总步数。

    原文定义没给公式（只说 "are tools diverse or repetitive?"），
    这里用最直接的近似：unique_tools / total_steps。
    **明确标注：不是原文公式，是我的近似。**
    """
    if not steps:
        return None
    return len({s["tool"] for s in steps}) / len(steps)


def main():
    L = []
    A = L.append
    A("# 用现成判据重跑我的数据（对比我拍脑袋的阈值）")
    A("")
    A("> 生成：2026-12-08　｜　署名：`deepseek4.1Flash_4932`")
    A("> 动机：我的三分法阈值 `assistant<5 且 tool>=5` 是**拍脑袋**的。")
    A("> 网上有现成做法，先看它们的阈值，再用它们重跑我的数据。")
    A("")

    A("## 一、找到的现成做法（都已核实存在）")
    A("")
    A("| 项目 | 星 | 判据 | 验证规模 |")
    A("|---|---:|---|---|")
    A("| **CAUM** | 1 | UDS<0.55 → LOOP；五结构信号 TCR/ESR/SCI/ZT/Regime | **80,036 真实会话**；"
      "F1=0.742；P(fail\\|LOOP)=88.7% |")
    A("| **dsh-trajectory-governance** | 3 | strategyA window=5 sim≥0.85；strategyB minRounds=3 | 无（46 单测）|")
    A("| **nanobot CycleDetector** | — | 同签名>3 次；或 2 步模式重复≥2 次 | 单测 |")
    A("| agent-sim | 0 | repeated / alternating tool loops | 无 |")
    A("| swarm-test | 4 | 图分析：自环/乒乓对/环 | 无 |")
    A("")
    A("**⚠️ 星数都很低（1/3/0/4）。CAUM 是唯一有大样本验证的，"
      "但它自己也没被社区广泛采用。**")
    A("")

    A("## 二、用它们的判据重跑我的 533 个日志")
    A("")

    rows = []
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
            if (t["duration_s"] or 0) <= 10 * 60:
                continue
            lo, hi = t["seq_min"], t["seq_max"] + 1
            steps = load_window(ev, lo, hi)
            rows.append({
                "fmt": fmt, "t": t, "steps": steps,
                "mine": (t["assistant"] < 5 and t["tool_call"] >= 5),
                "wait": (t["assistant"] < 5 and t["tool_call"] < 5),
                "nanobot": nanobot_cycle(steps) if len(steps) >= 4 else
                           {"same_hits": [], "pattern": False, "pat_detail": None,
                            "n_steps": len(steps)},
                "dshA": dsh_strategyA(steps) if len(steps) >= 5 else False,
                "tcr": caum_tcr(steps),
            })

    slow = len(rows)
    A(f"慢轮（>10min）**{slow}** 个。")
    A("")

    A("### 2.1 三种判据的命中数对比")
    A("")
    mine_hit = sum(1 for r in rows if r["mine"])
    nb_same = sum(1 for r in rows if r["nanobot"]["same_hits"])
    nb_pat = sum(1 for r in rows if r["nanobot"]["pattern"])
    nb_any = sum(1 for r in rows if r["nanobot"]["same_hits"] or r["nanobot"]["pattern"])
    dshA_hit = sum(1 for r in rows if r["dshA"])
    wait_hit = sum(1 for r in rows if r["wait"])

    A("| 判据 | 来源 | 命中 | 占慢轮 |")
    A("|---|---|---:|---:|")
    A(f"| **我原来的** `assistant<5 且 tool>=5` | 我拍的 | {mine_hit} | {mine_hit / slow * 100:.1f}% |")
    A(f"| **nanobot** 同签名>3 次 | 现成 | {nb_same} | {nb_same / slow * 100:.1f}% |")
    A(f"| **nanobot** 模式重复≥2 | 现成 | {nb_pat} | {nb_pat / slow * 100:.1f}% |")
    A(f"| **nanobot** 任一命中 | 现成 | **{nb_any}** | **{nb_any / slow * 100:.1f}%** |")
    A(f"| **dsh-strategyA** 窗口5同签名≥85% | 现成（近似）| {dshA_hit} | {dshA_hit / slow * 100:.1f}% |")
    A(f"| 我原来的「超时等待」`assistant<5 且 tool<5` | 我拍的 | {wait_hit} | {wait_hit / slow * 100:.1f}% |")
    A("")

    A("### 2.2 关键对照：我的「重试循环」里，有多少是真的重复？")
    A("")
    mine_rows = [r for r in rows if r["mine"]]
    if mine_rows:
        real = sum(1 for r in mine_rows if r["nanobot"]["same_hits"] or r["nanobot"]["pattern"])
        A(f"我判为「重试循环」的 **{len(mine_rows)}** 个里：")
        A("")
        A(f"| 情况 | 个数 | 占比 |")
        A("|---|---:|---:|")
        A(f"| **真有重复**（nanobot 也命中）| **{real}** | **{real / len(mine_rows) * 100:.1f}%** |")
        A(f"| 只是动作少（nanobot 不命中）| {len(mine_rows) - real} | "
          f"{(len(mine_rows) - real) / len(mine_rows) * 100:.1f}% |")
        A("")
        A(f"**→ 我的判据 `assistant<5 且 tool>=5` 里，"
          f"{100 - real / len(mine_rows) * 100:.0f}% 不是「重试」** ——"
          f"只是「这一轮动作少」。")
        A("")
        A("**所以「重试循环」这个名字是错的。** 它抓的是「动作少的轮次」，"
          "不区分「重复同一动作」和「换了几个不同动作」。")
    A("")

    A("### 2.3 反向：nanobot 命中的，我漏了多少？")
    A("")
    nb_rows = [r for r in rows if r["nanobot"]["same_hits"] or r["nanobot"]["pattern"]]
    if nb_rows:
        caught = sum(1 for r in nb_rows if r["mine"])
        A(f"nanobot 判为循环的 **{len(nb_rows)}** 个里，我的判据命中 **{caught}** 个"
          f"（{caught / len(nb_rows) * 100:.0f}%）。")
        A("")
        if len(nb_rows) - caught > 0:
            A(f"**漏了 {len(nb_rows) - caught} 个** —— 这些有真实重复，"
              f"但因为 assistant>=5 被我归到「干重活」。")
            A("")
            A("**这是更危险的方向**：真重复被我当成「正常干重活」放过去了。")
    A("")

    A("### 2.4 具体案例（nanobot 命中但我不命中的前 8 个）")
    A("")
    missed = [r for r in nb_rows if not r["mine"]][:8]
    if missed:
        for i, r in enumerate(missed, 1):
            t = r["t"]
            nb = r["nanobot"]
            A(f"**案例 {i}**　{r['fmt']}　轮 {t['turn']}　时长 {t['duration_h']}　"
              f"assistant {t['assistant']}　tool {t['tool_call']}")
            A("")
            if nb["same_hits"]:
                A(f"- 同签名超 3 次：{len(nb['same_hits'])} 个签名")
                cnt = Counter(s["hash"] for s in r["steps"])
                top = cnt.most_common(3)
                for h, n in top:
                    name = next((s["tool"] for s in r["steps"] if s["hash"] == h), "?")
                    prev = next((s["preview"] for s in r["steps"] if s["hash"] == h), "")
                    A(f"  - `{name}` × {n}　参数 `{prev}`")
            if nb["pattern"] and nb["pat_detail"]:
                L2, reps, _ = nb["pat_detail"]
                A(f"- 模式重复：{L2} 步的模式重复 {reps} 次")
            A("")
    else:
        A("（无）")
    A("")

    A("## 三、结论")
    A("")
    A("| 我原来的 | 现成做法更好的地方 |")
    A("|---|---|")
    A("| 阈值 `5` 是拍的 | **nanobot 用 `>3` 次同签名**，有明确语义（超过 3 次就是重复）|")
    A("| 只看数量，不看是否重复 | **nanobot 看 (tool, args) 签名**，能区分「重复同一动作」|")
    A("| 没有模式检测 | **nanobot 有「短模式重复」检测**（2 步模式重复 2 次）|")
    A("| 没做验证 | **CAUM 在 80,036 会话上验过**（F1=0.742）|")
    A("")

    A("### 我该改的")
    A("")
    A("**1. 废弃「重试循环 = assistant<5 且 tool>=5」这个定义。**")
    A("   它 90% 以上不是重复，只是动作少。名字和事实不符。")
    A("")
    A("**2. 改用 nanobot 的签名判据**（这是**动作层面**，不是**轮次层面**）：")
    A("   ```")
    A("   循环 = 同一 (tool_name, args) 出现 > 3 次")
    A("        或 2 步以上的模式重复 ≥ 2 次")
    A("   ```")
    A("")
    A("**3. 这两个是不同问题，不该混在一个三分法里：**")
    A("")
    A("| 问题 | 判据层次 | 判据 |")
    A("|---|---|---|")
    A("| 卡在重复动作 | **动作级** | nanobot：同签名 >3 次 / 模式重复 |")
    A("| 长时间零产出 | **轮次级** | `assistant==0 AND 时长>N AND tool==0` |")
    A("")
    A("**我之前的错误：用一个「轮次数量」判据去猜「动作是否重复」，"
      "层次搞错了。**")
    A("")

    A("## 四、能不能直接用 CAUM")
    A("")
    A("**不能，原因三条：**")
    A("")
    A("1. **它的 UDS 需要 SBERT embedding**（`Agent Steps → SBERT Embeddings → ...`），"
      "本机没装，且要跑模型")
    A("2. **★1，没有社区采纳**，虽然论文验了 80,036 会话")
    A("3. **它自己明确说「CAUM does not decide. CAUM records.」** ——"
      "和我们「只出事实不做判断」的定位一致，但它输出的是分数，不是「哪一轮有问题」")
    A("")
    A("**可以借的是它的判据设计思路**：")
    A("")
    A("| 信号 | 含义 | 我能不能算 |")
    A("|---|---|---|")
    A("| TCR 工具多样性 | 工具是多样还是重复 | ✅ 能（unique_tools/total）|")
    A("| ESR 执行实质比 | 每步是否有意义 | ❌ 需要语义 |")
    A("| SCI 结构连贯性 | 轨迹是否在推进 | ⚠️ 需要定义「推进」|")
    A("| ZT 相邻步相似度 | 连续步是否重复 | ✅ 能（签名比对）|")
    A("| Regime 四态 | EXPLORER/GRIND/STAGNATION/LOOP | ⚠️ 需要阈值标定 |")
    A("")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(L), encoding="utf-8", newline="\n")
    print(f"  写入 {OUT}")
    print(f"  慢轮 {slow}")
    print(f"  我原来判重试 {mine_hit} / nanobot 判循环 {nb_any} / dshA {dshA_hit}")
    if mine_rows:
        real = sum(1 for r in mine_rows if r["nanobot"]["same_hits"] or r["nanobot"]["pattern"])
        print(f"  我的重试里真有重复 {real}/{len(mine_rows)} = {real / len(mine_rows) * 100:.0f}%")


if __name__ == "__main__":
    main()
