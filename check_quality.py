# -*- coding: utf-8 -*-
r"""给 ACAS 的每个功能做**规则化质量评分**（零 token，纯规则）。

## 为什么需要它

`check_structure.py` 只查**结构**（有没有文件、行数够不够），不查**质量**。
结果：32 个功能里有多少是「3 行表格 + 一句话理由」的空壳，没人知道。

## 判据（每条都能对应到 ACAS 自己的规则）

| # | 判据 | 对应哪条规则 |
|---:|---|---|
| 1 | 有反例 / 踩坑 | 铁律 §9「写正例，不只写禁令」的反面 |
| 2 | 有「怎么验」 | `02-proof`「缺证据算未完成」 |
| 3 | 有证据分级 A/B/C/D | 全库证据制度 |
| 4 | 有正例 | 铁律 §9 正例 |
| 5 | 有边界 / 代价 | `ref-gotchas` 第 4 条「判据要可证伪」 |
| 6 | **篇幅与文档类型相称**（见下） | 铁律 §9「规则文件自己也要有纪律」 |
| 7 | `meta.json` 摘要 ≥3 条 | `check_structure` 硬要求 |

## 判据 6 的修正（2026-12-15，用户裁决）

### 原来错在哪

原判据是 **「行数 < 500」一刀切**，而且注释写着「`check_structure` 的拆分判据」——
**但 `check_structure.py` 里根本没有 500**（逐行查过）。指向了一个不存在的判据。

更根本的问题是：**它量的是「文件总行数」，不是「信息量」。**

| 文档 | 总行数 | 表格 | 空行 | 实质正文 |
|---|---:|---:|---:|---:|
| `metric-diagnose` | 592 | 190（32%）| 186（31%）| ≈194 |
| `metric-score` | 590 | 117（19%）| 172（29%）| ≈247 |

三份超限文件的实质正文都远低于 500，行数是被表格和空行撑起来的。

### 现在的判据：按**文档类型**分别设限

用户 2026-12-15 的原话：

> 「Agent 记忆管理优化，Agent 自我迭代更新，Agent 先进方法论这些
> 都经过至少 100 轮次的讨论」

**这句话决定了判据该长什么样**：100+ 轮讨论的结晶，不能因为"文件长了"就打折。

`meta.json` 可选用 `kind` 字段声明类型，不同类型不同字数上限：

| `kind` | 含义 | 上限 | 为什么 |
|---|---|---:|---|
| `record` | 实证记录（试出来的，含自我推翻） | **1500** | 转折过程本身就是价值，删了就断链 |
| `ledger` | 台账（只增不改的踩坑/变更） | **800** | 越写越长是设计意图，不是缺陷 |
| `manual` | 手册 / 参考 / 索引 | **500** | 这类该控制篇幅，长说明该拆 |
| *(不填)* | 未分类 | **500** | **保守默认**，行为与修正前一致 |

**为什么默认仍是 500**：不给所有人开口子。**只有明确声明"我是记录/台账"才豁免。**
没声明的按手册要求 —— 宁可严，不要宽。

**为什么这不等于"放水"**：
- `record` / `ledger` 仍然有上限（1500 / 800），不是无限
- 判据 1–5（反例/怎么验/证据分级/正例/边界）**一条都没放宽**
- 超限的判定从「行数」变成「行数 vs 该类型上限」，**声明类型要写理由**

## 已知局限（必须说清）

**行数与分数相关系数 = 0.561（中度相关，2026-12-11 实测，样本 32）。**

这意味着：**部分分数是靠长度撑起来的**，不是纯粹的质量。
- ✅ 有区分力：7 个不同分值，14–100 分
- ⚠️ 但「行数 < 100 且 ≥86 分」的**一个都没有** —— 短文件天然难拿高分

**所以它适合用来「找空壳」，不适合用来「排名」。**
`limit-two-strikes`（20 行 / 14 分）实测只有一张 3 行表格，
说明「低分 = 空壳」这条判据是准的。

**修正判据 6 之后，这条局限仍然存在** —— 判据 1–5 仍是关键词命中，
写得多仍然更容易命中。**这是规则化评分的固有局限，不是这次改动引入的。**

## 用法

    python check_quality.py              # 全部打分
    python check_quality.py --low 60     # 只看 < 60 分的
    python check_quality.py --json       # 机器可读

退出码：
    0  全部 >= 阈值（默认 60）
    4  有功能低于阈值（会把它们列出来）

## 不做的事

- **不改任何 FEATURE.md**（只读）
- **不自动补内容**（补内容是人的事，不是脚本的）
- **不当作排名**（见「已知局限」）
- **不替你判断该是哪种 kind** —— 那是作者的事，脚本只按声明的算
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

RULES = [
    ("反例/踩坑", r"反例|踩坑|我犯过|错误的做法|❌|✗|不对"),
    ("怎么验", r"怎么验|验证|判据|可复现|实测|命令：|```bash"),
    ("证据分级", r"[（(]?[ABCD][）)]?\s*级|证据等级|实测（|推断"),
    ("正例", r"正例|应该这样写|✓|✅|正确做法"),
    ("边界/代价", r"代价|风险|代价是|会坏|盲点|局限"),
]

# 文档类型 → 行数上限（2026-12-15 修正：原来一刀切 500）
# 依据：用户 2026-12-15「这些经过至少 100 轮次的讨论」
# 详细理由见文件头「判据 6 的修正」
MAX_LINES = {
    "record": 1500,   # 实证记录：转折过程本身是价值
    "ledger": 800,    # 台账：越写越长是设计意图
    "manual": 500,    # 手册/参考/索引：该控制篇幅
}
DEFAULT_KIND = "manual"        # 不声明 = 按手册要求，保守
TOTAL = len(RULES) + 2         # + 篇幅 + meta


def score_one(md: Path, mj: Path) -> dict:
    if not md.exists():
        return {"lines": 0, "score": 0, "hits": [], "miss": ["无 FEATURE.md"],
                "kind": "?", "limit": 0}
    text = md.read_text(encoding="utf-8", errors="replace")
    n = len(text.splitlines())

    hits, miss = [], []
    for name, pat in RULES:
        (hits if re.search(pat, text, re.I) else miss).append(name)

    # ── 判据 6：篇幅与文档类型相称 ──
    # 从 meta.json 读 kind；不填或填错 → 按 manual（500）保守处理
    kind = DEFAULT_KIND
    ok_meta = False
    if mj.exists():
        try:
            meta = json.loads(mj.read_text(encoding="utf-8"))
            ok_meta = len(meta.get("summary") or []) >= 3
            k = (meta.get("kind") or "").strip().lower()
            if k in MAX_LINES:
                kind = k
            elif k:
                # 填了但不在允许集合里 → 当作 manual，但要在 miss 里点出来
                miss.append(f"kind={k}无效")
        except Exception:
            pass

    limit = MAX_LINES[kind]
    (hits if n <= limit else miss).append(
        f"篇幅<={limit}({kind})" if n <= limit
        else f"篇幅{n}>{limit}({kind})")

    (hits if ok_meta else miss).append(
        "meta摘要>=3" if ok_meta else "meta摘要<3")

    return {"lines": n, "score": round(len(hits) / TOTAL * 100),
            "hits": hits, "miss": miss, "kind": kind, "limit": limit}


def main() -> int:
    ap = argparse.ArgumentParser(description="功能质量评分（零 token）")
    ap.add_argument("--low", type=int, default=60,
                    help="低于此分视为待改进（默认 60）")
    ap.add_argument("--json", action="store_true", help="输出 JSON")
    a = ap.parse_args()

    rows = []
    for pkg in sorted(ROOT.glob("[0-9][0-9]-*")):
        fd_dir = pkg / "features"
        if not fd_dir.is_dir():
            continue
        for fd in sorted(fd_dir.iterdir()):
            if not fd.is_dir():
                continue
            r = score_one(fd / "FEATURE.md", fd / "meta.json")
            r.update({"pkg": pkg.name, "id": fd.name})
            rows.append(r)

    if not rows:
        print("[错误] 没找到任何功能目录", file=sys.stderr)
        return 2

    low = [r for r in rows if r["score"] < a.low]

    if a.json:
        print(json.dumps({"total": len(rows), "low": len(low),
                          "threshold": a.low, "rows": rows},
                         ensure_ascii=False, indent=2))
        return 0 if not low else 4

    print(f"# 功能质量评分（规则化，零 token）\n")
    print(f"  {'包':<12}{'功能':<26}{'类型':>7}{'行数':>5}{'上限':>5}{'分':>5}  缺哪项")
    print("  " + "-" * 98)
    for r in rows:
        m = "、".join(r["miss"]) if r["miss"] else "—"
        flag = " ⚠" if r["score"] < a.low else ""
        print(f"  {r['pkg']:<12}{r['id']:<26}{r['kind']:>7}"
              f"{r['lines']:>5}{r['limit']:>5}{r['score']:>5}{flag}  {m[:36]}")

    scores = [r["score"] for r in rows]
    print()
    print(f"  样本 {len(rows)}　最高 {max(scores)}　最低 {min(scores)}"
          f"　平均 {sum(scores)/len(scores):.1f}")
    print(f"  低于 {a.low} 分的：{len(low)} 个")

    if low:
        print()
        print(f"  待改进候选（< {a.low}）：")
        for r in sorted(low, key=lambda x: x["score"])[:10]:
            print(f"    {r['pkg']}/{r['id']}  {r['score']} 分  "
                  f"缺: {'、'.join(r['miss'])}")
        print()
        print("  怎么改（只给人看，脚本不自动改）:")
        print("    缺「反例」→ 加一段「我犯过的错」；")
        print("    缺「怎么验」→ 给一条可复现命令；")
        print("    缺「证据分级」→ 给结论标 A/B/C/D；")
        print("    缺「正例」→ 给一个「应该这样写」的样例。")
        return 4

    print(f"\n  ✓ 全部 >= {a.low}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
