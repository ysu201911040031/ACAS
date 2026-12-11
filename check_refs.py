# -*- coding: utf-8 -*-
r"""核查 FEATURE.md 里的「代码引用」是否真的存在。

## 为什么需要它（2026-12-12 我自己踩的两次）

### 事故 1：引用了不存在的行

我在 `03-scope/features/limit-depth/FEATURE.md` 里写了：

    `protocol/validate.ts:67`；`schema.json:35` 允许到 2^53

**`schema.json:35` 在源材料里根本没有** —— 我以为有，实际没有。

### 事故 2：把两个不同位置缝成一个

同一段里我把 `MAX_HOPS = 8` 的位置写成 `validate.ts`，
**实际是 `decide.ts:46`**（`validate.ts:67` 是另一件事：不校验 hops 上限）。

> **根因**：我是「凭记忆写引用」，而不是「打开源材料抄」。

## 判据（两类分开）

| 类型 | 例子 | 核什么 |
|---|---|---|
| **A. 本项目代码** | `orchestrate.py:1621` | **读那个文件，核行号是否越界** |
| **B. 外部项目** | `decide.ts:46` / `schema.json:35` | **必须在 `06-research` 或 `ref-gotchas` 的转录里找到同样字符串** |

**为什么 B 只核转录、不核原仓库**：
外部仓库一个都没克隆（见 `REFS.md`），
所以这里的结论只能是 **C 级（转录）**，不能冒充 A 级。
**要升级到 A 级，必须先克隆那个仓库。**

## 用法

    python check_refs.py                    # 全库
    python check_refs.py <某个 FEATURE.md>   # 单个

退出码：
    0  全部通过
    7  有引用找不到

## 不做的事

- 不改任何 FEATURE.md（只读）
- 不判断「引用得对不对」（只判断「存不存在」）——
  引用存在但理解错了，这个工具抓不到
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# 转录外部项目的文件
SRC_GLOBS = [ROOT / "06-research", ROOT / "01-core" / "features" / "ref-gotchas"]
src_text = ""
for g in SRC_GLOBS:
    if g.is_dir():
        for p in g.rglob("FEATURE.md"):
            src_text += p.read_text(encoding="utf-8", errors="replace")

# 本项目代码（可按行号直查）
OWN = {
    "orchestrate.py": ROOT / "01-core" / "scripts" / "orchestrate.py",
    "alpha_omega.py": ROOT / "05-metrics" / "scripts" / "alpha_omega.py",
    "diagnose.py": ROOT / "05-metrics" / "scripts" / "diagnose.py",
    "recycle.py": ROOT / "01-core" / "scripts" / "recycle.py",
}
OWN_LINES = {n: p.read_text(encoding="utf-8", errors="replace").splitlines()
             for n, p in OWN.items() if p.exists()}

REF = re.compile(r"\b([A-Za-z0-9_.\-]+\.(?:ts|tsx|js|py|json|yaml|yml)):(\d+)")


def main() -> int:
    args = sys.argv[1:]
    targets = ([Path(x) for x in args] if args
               else sorted(ROOT.rglob("features/*/FEATURE.md")))

    bad_total = 0
    checked = 0
    for p in targets:
        if not p.exists() or "_archive" in str(p):
            continue
        text = p.read_text(encoding="utf-8", errors="replace")
        refs = sorted(set(REF.findall(text)))
        if not refs:
            continue
        bad = []
        for fname, line_s in refs:
            checked += 1
            ln = int(line_s)
            if fname in OWN_LINES:
                n = len(OWN_LINES[fname])
                if not (1 <= ln <= n):
                    bad.append(f"{fname}:{ln}  ← 行号越界（文件 {n} 行）")
            elif f"{fname}:{ln}" not in src_text:
                bad.append(f"{fname}:{ln}  ← 源材料里找不到（C 级不可冒充 A 级）")
        if bad:
            bad_total += len(bad)
            print(f"  {p.relative_to(ROOT)}")
            for b in bad:
                print(f"    ✗ {b}")
            print()

    print(f"  检查 {len(targets)} 个文件 / {checked} 处引用，"
          f"{bad_total} 处有问题")
    if bad_total == 0:
        print("  ✓ 全部通过（本项目代码核行号，外部引用核转录）")
    return 0 if bad_total == 0 else 7


if __name__ == "__main__":
    sys.exit(main())
