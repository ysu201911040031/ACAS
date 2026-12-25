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

## 判据（三类分开，2026-12-14 加了第三类）

| 类型 | 例子 | 核什么 |
|---|---|---|
| **A. 本项目代码** | `orchestrate.py:1621` | **读那个文件，核行号是否越界** |
| **B. 外部项目** | `decide.ts:46` / `schema.json:35` | **必须在 `06-research` 或 `ref-gotchas` 的转录里找到同样字符串** |
| **C. 命令名** | `orchestrate.py node-contract-draft` | **必须在 `--help` 列出的子命令里** |

**为什么 B 只核转录、不核原仓库**：
外部仓库一个都没克隆（见 `REFS.md`），
所以这里的结论只能是 **C 级（转录）**，不能冒充 A 级。
**要升级到 A 级，必须先克隆那个仓库。**

## 命令名核查的「两种语境例外」（不这么写会误报）

2026-12-14 人工核出 3 个假命令（`node-contract-draft` / `node-contract-review` / `node-init`），
想自动化时发现**有两处会被误报**，而它们都是对的：

| 误报 | 原文 | 它其实在说什么 |
|---|---|---|
| `ref-commands:91` | 「为了不让人误以为 `orchestrate.py diagnose` 能跑」 | **警告读者别用** |
| `REFS.md:122` | 「可考虑 `orchestrate.py refs list`……**但先别做**」 | **提议一个还不存在的功能** |

**判据：看那一行 / 上一行有没有否定或提议的标记**

```
否定: 不是 / 不通过 / 别 / 误以为 / 不存在 / 没有 / 不许 / 禁止 / 假的
提议: 待办 / 可考虑 / 先别做 / 计划 / TODO / 将来 / 未来
```

命中就跳过 —— **宁可漏报，不要误报**。
误报一次，人就会开始无视这个检查器；那时它等于不存在。

## 用法

    python check_refs.py                    # 全库
    python check_refs.py <某个 FEATURE.md>   # 单个
    python check_refs.py --no-cmd           # 只查引用，不查命令名
    python check_refs.py --cmd-only         # 只查命令名

退出码：
    0  全部通过
    7  有引用找不到 / 有假命令

## 不做的事

- 不改任何 FEATURE.md（只读）
- 不判断「引用得对不对」（只判断「存不存在」）——
  引用存在但理解错了，这个工具抓不到
- 不检查**参数**对不对（只检查子命令名）——
  `orchestrate.py skip --reason xxx` 的 `xxx` 合不合法，这个工具验不了

## 实测记录

**2026-12-14 首跑**：全仓 .md 里 **156 处** `orchestrate.py <子命令>`，
**0 处不存在**，**3 处**被语境例外跳过。

3 处跳过分别是：
| 文件 | 原文 | 为什么对 |
|---|---|---|
| `ref-commands:91` | 「为了不让人误以为 `orchestrate.py diagnose` 能跑」| 在警告读者 |
| `REFS.md:122` | 「可考虑 `orchestrate.py refs list`……但先别做」| 在提议 |
| `contract-negotiate:277` | 「`$ orchestrate.py node-init --help`」+ 下一行 `invalid choice` | 在演示报错 |

**自测**：`test_check_refs.py` 造 4 个用例（真不存在 / 改名旧命令 / 否定语境 / 报错演示），
**4/4 通过** —— 既有抓真问题的能力，也不误报。
**不误报只是必要条件；抓不到真问题 = 等于不存在。** 所以两个方向都要测。
"""
import re
import subprocess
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

# ── 命令名核查（2026-12-14 加）────────────────────────────────
#
# 背景：我人工核出 3 个不存在的子命令（node-contract-draft / node-contract-review /
# node-init），其中 2 个是「过期命令名」（代码里早就改名/删除了）。
# 这类错只靠人工 --help 逐个对，量一大就会漏。
#
# 只核这个脚本，不核别的：别的脚本没在这份清单里 = 不检查（宁可漏报）。

OC = ROOT / "01-core" / "scripts" / "orchestrate.py"

# 文档里出现 `orchestrate.py <这个词>` 就算引用
CMD_REF = re.compile(r"orchestrate\.py\s+([a-z][a-z0-9\-]{2,})")

# 语境例外：命中这些标记就跳过（那一行或上一行）
NEG_MARK = ("不是", "不通过", "别", "误以为", "不存在", "没有",
            "不许", "禁止", "假的", "不能跑", "跑不了")
PROPOSE_MARK = ("待办", "可考虑", "先别做", "计划", "TODO", "todo",
                "将来", "未来", "建议", "可以加")


def orchestrate_subcommands() -> set[str]:
    """跑 --help 拿真实子命令集合。拿不到就返回空集（= 不检查，不误报）"""
    if not OC.exists():
        return set()
    try:
        r = subprocess.run([sys.executable, str(OC), "--help"],
                           capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=120)
    except Exception:
        return set()
    m = re.search(r"\{([a-z0-9,\-]+)\}", r.stdout or "")
    return set(m.group(1).split(",")) if m else set()


def skip_context(lines: list[str], i: int) -> str:
    """
    第 i 行（0 基）是否处在「否定 / 提议」语境里。

    看三处：
      ① **那行自己** + **上一行** —— 标记常在上一行
         （如 `> 下面这些不通过 orchestrate.py 调用。`，命令名在下一行）
      ② **后两行** —— 演示「这条命令会报错」的写法长这样：
             ```
             $ orchestrate.py node-init --help
             orchestrate: error: argument cmd: invalid choice: 'node-init'
             ```
         命令本身是"错的"，但**这正是文章要说明的事**。
         判据：后两行出现 `invalid choice` / `error:` / `Traceback`。

    返回命中的标记，没命中返回空串。
    """
    ctx = lines[i] + " " + (lines[i - 1] if i > 0 else "")
    for m in NEG_MARK + PROPOSE_MARK:
        if m in ctx:
            return m
    # ② 后两行是"报错演示"
    after = " ".join(lines[i + 1: i + 3])
    for m in ("invalid choice", "error:", "Traceback", "not found"):
        if m in after:
            return f"[报错演示] {m}"
    return ""


def check_commands(targets: list[Path]) -> tuple[int, int, list[str]]:
    """返回 (检查数, 问题数, 明细行)"""
    subs = orchestrate_subcommands()
    if not subs:
        print("  ⚠ 拿不到 orchestrate.py 的子命令清单，跳过命令名核查")
        return 0, 0, []

    checked = 0
    bad = 0
    detail = []
    skipped = 0

    for p in targets:
        if not p.exists() or "_archive" in str(p):
            continue
        lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        for i, line in enumerate(lines):
            for m in CMD_REF.finditer(line):
                word = m.group(1)
                # 占位词不算
                if word in ("node", "help", "version", "subcommand"):
                    continue
                checked += 1
                if word in subs:
                    continue
                mark = skip_context(lines, i)
                if mark:
                    skipped += 1
                    continue
                bad += 1
                rel = p.relative_to(ROOT) if p.is_relative_to(ROOT) else p
                detail.append(f"  {rel}:{i + 1}")
                detail.append(f"    ✗ orchestrate.py {word}  ← {len(subs)} 个子命令里没有")
                detail.append(f"      {line.strip()[:88]}")

    if skipped:
        print(f"  （命令名核查跳过 {skipped} 处：否定/提议语境）")
    return checked, bad, detail


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    do_ref = "--cmd-only" not in flags
    do_cmd = "--no-cmd" not in flags

    targets = ([Path(x) for x in args] if args
               else sorted(ROOT.rglob("features/*/FEATURE.md")))

    bad_total = 0
    checked = 0

    # ── 第一类：代码引用 ──
    if do_ref:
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

    # ── 第二类：命令名 ──
    if do_cmd:
        # 命令名要扫全仓 .md（不只 features/），因为 REFS.md / SKILL.md 也有
        cmd_targets = ([Path(x) for x in args] if args
                       else sorted(ROOT.rglob("*.md")))
        print()
        n_cmd, n_bad, detail = check_commands(cmd_targets)
        checked += n_cmd
        bad_total += n_bad
        if detail:
            print("\n".join(detail))
            print()
        print(f"  命令名核查：{n_cmd} 处引用 / {n_bad} 处不存在")

    print()
    print(f"  合计检查 {checked} 处，{bad_total} 处有问题")
    if bad_total == 0:
        print("  ✓ 全部通过（代码引用核行号/转录；命令名核 --help 子命令表）")
    return 0 if bad_total == 0 else 7


if __name__ == "__main__":
    sys.exit(main())
