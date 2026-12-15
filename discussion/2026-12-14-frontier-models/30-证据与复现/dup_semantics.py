#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
dup_semantics.py —— ACAS 缺的那个自检项原型

它查什么
--------
「同一语义在代码里有几份实现，实际生效的那份是不是唯一入口」

为什么需要它
------------
2026-12-14 圆桌实测发现三处同类问题：
  1. 路径是否在授权内：_allowed(严格) vs workspace-check(宽松)，宽松的在用
  2. 工作目录在哪：三种锚点（HERE / n["workdir"] / cwd）混用
  3. 契约镜像状态：4 处写 + 2 处不写，靠 cwd 碰运气

四个现有自检脚本（check_structure / check_quality / check_pluggable / check_refs）
一个都抓不到，因为它们查的是「有没有」，不查「一不一致」。

这个脚本查「一不一致」。

用法
----
    python dup_semantics.py                    # 默认扫 01-core/scripts/orchestrate.py
    python dup_semantics.py --file X.py
    python dup_semantics.py --json

退出码
------
    0 = 没发现绕过
    1 = 发现绕过（列出位置）
    2 = 文件读不到

已知局限（必须说清）
--------------------
1. 它靠「函数名 + 关键字」匹配，不是真正的语义分析。会漏掉间接调用。
2. 它只能发现「显式重复实现」，发现不了「通过变量传递绕过唯一入口」。
3. 规则表需要人工维护——这是它最大的局限，也是它无法完全自动化的原因。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

# ── 语义规则表 ──────────────────────────────────────────
# 每条规则：语义名 → {唯一入口, 违规标志, 说明}
#
# 「唯一入口」= 应该被调用的函数名
# 「违规标志」= 在这段代码里出现，说明它自己实现了一遍
#
# ⚠️ 这张表必须人工维护。这是本工具的诚实边界。

RULES = [
    {
        "name": "路径是否在授权范围内",
        "authority": "_allowed",
        "violation": ["endswith(\"/\" +", "ap in cn", "cn in ap"],
        "why": "全仓唯一正确实现是 _allowed（精确相等+前缀）。"
               "任何自己拼子串匹配的地方都会引入 .bak / 后缀注入 等绕过。",
        "known_bad": "cmd_workspace_check:2295 用了四个条件含裸子串",
    },
    {
        "name": "工作目录解析",
        "authority": "_workdir / n['workdir']",
        "violation": ["Path.cwd()"],
        "why": "_workdir 用 cwd 是设计；但业务代码直接调 _workdir(..., Path.cwd()) "
               "或自己拼 Path.cwd()/work/ 就是绕过节点登记的 workdir。",
        "known_bad": "cmd_claim:407 显式传 Path.cwd()；cmd_work_init 用 cwd 覆盖 workdir",
    },
    # ⚠️ 原第三条规则（"读 allowed_paths 做判定"）已删除。
    #
    # 删除原因：第一次跑时它对 859/1500/4051 三处误报 —— 那三处是
    # "渲染成文档"/"查路径宽度"/"打印清单"，本来就不该走 _allowed。
    #
    # 这正是这类工具的固有限制：**关键字匹配分不清"读来做判定"和"读来显示"**。
    # 要分清必须做语义分析，成本高一个量级。
    #
    # 保留在注释里，是为了让下一个改这个文件的人知道：这条规则的失败长什么样。
]

# 允许出现这些关键字的地方（打印、渲染、写路径、存在性检查）
ALLOW_CONTEXT = (
    "L.append",      # 渲染成文档
    "print(",        # 打印
    "cur = list(",   # 增补路径
    "filled = bool", # 存在性判断
    "if not n.get",  # 存在性判断
    "paths = [",     # 分类用（不是匹配）
)


def find_function_bounds(lines: list[str]) -> list[tuple[int, int, str]]:
    """返回 [(起始行0基, 结束行0基, 函数名)]"""
    bounds = [i for i, l in enumerate(lines)
              if re.match(r"^(def |class |if __name__)", l)]
    out = []
    for i in bounds:
        m = re.match(r"^def (\w+)", lines[i])
        if not m:
            continue
        end = next((b for b in bounds if b > i), len(lines))
        out.append((i, end, m.group(1)))
    return out


def scan(path: Path) -> list[dict]:
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    funcs = find_function_bounds(lines)
    findings = []

    for rule in RULES:
        for start, end, fname in funcs:
            # 唯一入口函数本身不算违规
            if rule["authority"].split(" ")[0].lstrip("_") in fname:
                continue
            body = lines[start:end]
            for offset, line in enumerate(body):
                if any(v in line for v in rule["violation"]):
                    # 排除「打印/渲染/存在性判断」这类正当用法
                    if any(ac in line for ac in ALLOW_CONTEXT):
                        continue
                    # 排除注释
                    stripped = line.strip()
                    if stripped.startswith("#"):
                        continue
                    findings.append({
                        "semantics": rule["name"],
                        "should_use": rule["authority"],
                        "why": rule["why"],
                        "function": fname,
                        "line": start + offset + 1,
                        "code": stripped[:110],
                    })
    return findings


def main() -> int:
    ap = argparse.ArgumentParser(description="查同一语义的多份实现")
    ap.add_argument("--file", default="01-core/scripts/orchestrate.py")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    p = Path(a.file)
    if not p.exists():
        # 相对脚本目录再试一次
        p = Path(__file__).resolve().parent / a.file
    if not p.exists():
        print(f"读不到 {a.file}", file=sys.stderr)
        return 2

    findings = scan(p)

    if a.json:
        print(json.dumps(findings, ensure_ascii=False, indent=2))
        return 1 if findings else 0

    print(f"# 同一语义重复实现检查 · {p.name}\n")
    print(f"规则 {len(RULES)} 条　命中 {len(findings)} 处\n")

    if not findings:
        print("✓ 没有发现绕过唯一入口的实现。")
        return 0

    by_sem = {}
    for f in findings:
        by_sem.setdefault(f["semantics"], []).append(f)

    for sem, items in by_sem.items():
        print(f"## {sem}　（应统一走 `{items[0]['should_use']}`）")
        print()
        print(f"{items[0]['why']}")
        print()
        for it in items:
            print(f"  {p.name}:{it['line']}  [{it['function']}]")
            print(f"    {it['code']}")
        print()

    print("判定：**存在绕过统一入口的实现。**")
    print("这不是「代码风格问题」——每一处都是一个可能与环境不一致的判定点。")
    return 1


if __name__ == "__main__":
    sys.exit(main())
