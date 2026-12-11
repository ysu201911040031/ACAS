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
| 6 | 行数 < 500 | `check_structure` 的拆分判据 |
| 7 | `meta.json` 摘要 ≥3 条 | `check_structure` 硬要求 |

## 已知局限（必须说清）

**行数与分数相关系数 = 0.561（中度相关，2026-12-11 实测，样本 32）。**

这意味着：**部分分数是靠长度撑起来的**，不是纯粹的质量。
- ✅ 有区分力：7 个不同分值，14–100 分
- ⚠️ 但「行数 < 100 且 ≥86 分」的**一个都没有** —— 短文件天然难拿高分

**所以它适合用来「找空壳」，不适合用来「排名」。**
`limit-two-strikes`（20 行 / 14 分）实测只有一张 3 行表格，
说明「低分 = 空壳」这条判据是准的。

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
TOTAL = len(RULES) + 2      # + 行数 + meta


def score_one(md: Path, mj: Path) -> dict:
    if not md.exists():
        return {"lines": 0, "score": 0, "hits": [], "miss": ["无 FEATURE.md"]}
    text = md.read_text(encoding="utf-8", errors="replace")
    n = len(text.splitlines())

    hits, miss = [], []
    for name, pat in RULES:
        (hits if re.search(pat, text, re.I) else miss).append(name)

    (hits if n < 500 else miss).append(
        "行数<500" if n < 500 else f"行数{n}>=500")

    ok_meta = False
    if mj.exists():
        try:
            ok_meta = len(json.loads(mj.read_text(
                encoding="utf-8")).get("summary") or []) >= 3
        except Exception:
            pass
    (hits if ok_meta else miss).append(
        "meta摘要>=3" if ok_meta else "meta摘要<3")

    return {"lines": n, "score": round(len(hits) / TOTAL * 100),
            "hits": hits, "miss": miss}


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
    print(f"  {'包':<12}{'功能':<26}{'行数':>5}{'分':>5}  缺哪项")
    print("  " + "-" * 90)
    for r in rows:
        m = "、".join(r["miss"]) if r["miss"] else "—"
        flag = " ⚠" if r["score"] < a.low else ""
        print(f"  {r['pkg']:<12}{r['id']:<26}{r['lines']:>5}"
              f"{r['score']:>5}{flag}  {m[:42]}")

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
