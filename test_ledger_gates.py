# -*- coding: utf-8 -*-
r"""乙的四条准入门槛 —— 可重跑的验收脚本（2026-12-25 补）。

为什么需要它
------------
2026-12-15 的汇报说「四轮 20 并发 20/20」，但仓库里只有 `ledger.py` 的内嵌自测
（测到 3 并发），**没有一份能重跑的门槛验收**。
「过了」这件事当时无法复现 —— 这个脚本就是补那一次缺失。

四条门槛（乙的原话：「若过不了这四条，先不要接第十个 agent。」）
------------------------------------------------------------
  1. 两人同读旧版本，分别回收 X 和 Y  → 两份回收都在，预算两笔均可对账
  2. 两人争领 X，成功者没收到回复又重试 → 只有一份当前授权
  3. 第 7 代超时，第 8 代获权，旧人晚交 → 旧件不能合入、不能解锁下游
  4. 同一回收单重放三次，再用同号换一份产物 → 一份回执、一次结算；换件明确冲突

隔离（很重要）
--------------
把 `01-core/scripts/{orchestrate.py,ledger.py}` 复制到临时目录运行。
**真 `state.json` 全程不碰**，跑完核对 md5 前后一致（不一致直接判失败）。

用法
----
    python test_ledger_gates.py           # 四条全过 exit=0；否则 exit=1
    python test_ledger_gates.py --keep    # 保留临时目录（排查用）

退出码：0 全过 / 1 有不过 / 2 环境问题（找不到脚本）
"""
from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "01-core" / "scripts"
PY = sys.executable

# 一份合法的回收单（六字段齐全，evidence 带命令词）
RECEIPT_OK = {
    "status": "partial",
    "changed": ["src/a.py"],
    "evidence": ["git -C . status --porcelain → 0 行（门槛夹具）"],
    "not_done": [],
    "next": "none",
    "budget": {"turns": 0, "tokens": 0},
}


def md5(p: Path) -> str:
    return hashlib.md5(p.read_bytes()).hexdigest()


def make_fixture(tmp: Path, node: str) -> None:
    """在临时 state.json 里造一个 active 节点 + 六个有实质内容的目录。

    不跑 contract-* 全流程：那是另一件事（流程本身有别的测试）。
    这里只要求 work-check 的判据能过 —— 六个目录各有 ≥40 字的非模板文件。
    """
    wd = tmp / "work" / node
    files = {
        "00-需求/BRIEF.md":
            "# 需求\n\n用户要求：把门槛夹具建好，验收只看当前代次的证据，不看历史。\n" * 2,
        "01-契约/CONTRACT.md":
            "# 契约\n\n可改路径 src/a.py；完成判据是 work-check --strict 退出码为 0。\n" * 2,
        "02-协作/DISPATCH.md":
            "# 协作\n\n派单原文与回复全文都留在临时目录，不写进真实账本。\n" * 2,
        "03-记录/LOG.md":
            "# 记录\n\n本次只做夹具，不改任何源码文件，也不写真实 state.json。\n" * 2,
        "04-产出/out.md":
            "# 产出\n\n夹具产物：一个 active 节点，六个目录各有实质内容，共 6 个文件。\n" * 2,
        "05-验收/REVIEW.md":
            "# 验收\n\n验收结论：夹具可用，work-check 的判定结果交给调用方断言。\n" * 2,
    }
    for rel, body in files.items():
        p = wd / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8", newline="\n")

    st = tmp / "state.json"
    if st.exists():
        d = json.loads(st.read_text(encoding="utf-8"))
    else:
        d = {"nodes": {}, "_version": 0}
    d["nodes"][node] = {
        "created_at": "2026-12-25 00:00:00", "state": "active", "version": 1,
        "allowed_paths": ["src/a.py"], "done_when": ["work-check --strict 退出码 0"],
        "clauses": {"strict": [], "advisory": [], "ignored": []},
        "rationale": "门槛夹具", "risks": "门槛夹具", "assumptions": [],
        "out_of_scope": [], "confirmed_at": "2026-12-25 00:00:00",
        "confirmed_by": "门槛夹具", "review_log": [], "workdir": str(wd),
        "claims": [], "receipts": [], "skipped": [],
        "budget": {"turns": 0, "tokens": 0, "history": []},
    }
    st.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run(tmp: Path, *args: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run([PY, str(tmp / "orchestrate.py"), *args],
                          cwd=str(tmp), capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=timeout)


def run_parallel(cmds: list[list[str]], cwd: Path) -> list[tuple[int, str]]:
    """同时起 N 个进程，返回 [(退出码, 合并输出)]。"""
    procs = [subprocess.Popen(c, cwd=str(cwd), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) for c in cmds]
    out = []
    for p in procs:
        so, se = p.communicate(timeout=180)
        out.append((p.returncode,
                    (so or b"").decode("utf-8", "replace")
                    + (se or b"").decode("utf-8", "replace")))
    return out


def read_state(tmp: Path) -> dict:
    return json.loads((tmp / "state.json").read_text(encoding="utf-8"))


# ── 门槛 1 ─────────────────────────────────────────────────────
def gate1(tmp: Path) -> list[tuple[str, bool, str]]:
    """两人同读旧版本，分别回收 X 和 Y → 两份回收都在，预算两笔均可对账。"""
    res: list[tuple[str, bool, str]] = []
    make_fixture(tmp, "g1")

    # 1a 存储层：两个进程各自 jload → 睡 0.4s → 各加一份 → jsave
    #    这是研究员 2026-12-15 复现「丢一份」的那个最小构造。
    worker = tmp / "w1.py"
    worker.write_text(
        "import importlib.util, sys, time\n"
        "from pathlib import Path\n"
        "tmp = Path(sys.argv[1]); who = sys.argv[2]\n"
        "spec = importlib.util.spec_from_file_location('orc', tmp / 'orchestrate.py')\n"
        "orc = importlib.util.module_from_spec(spec); spec.loader.exec_module(orc)\n"
        "d = orc.jload(orc.STATE, {'nodes': {}})\n"
        "time.sleep(0.4)\n"
        "d['nodes']['g1'].setdefault('receipts', []).append({'receipt_id': who, 'by': who})\n"
        "orc.jsave(orc.STATE, d)\n"
        "print('done', who)\n",
        encoding="utf-8", newline="\n")
    outs = run_parallel([[PY, str(worker), str(tmp), w] for w in ("A", "B")], tmp)
    d = read_state(tmp)
    ids = [r.get("receipt_id") for r in d["nodes"]["g1"].get("receipts", [])]
    res.append(("1a 存储层：两人各加一份，两份都在",
                sorted(ids) == ["A", "B"] and all(c == 0 for c, _ in outs),
                f"receipts={ids} exits={[c for c, _ in outs]}"))

    # 1b CLI 层：两个 receipt 进程并发交不同 id → 两份都在 + 预算两笔
    rec_a = dict(RECEIPT_OK)
    rec_b = dict(RECEIPT_OK)
    js_a = json.dumps(rec_a, ensure_ascii=False)
    js_b = json.dumps(rec_b, ensure_ascii=False)
    outs = run_parallel([
        [PY, str(tmp / "orchestrate.py"), "receipt", "g1", "--json", js_a, "--receipt-id", "R-A"],
        [PY, str(tmp / "orchestrate.py"), "receipt", "g1", "--json", js_b, "--receipt-id", "R-B"],
    ], tmp)
    d = read_state(tmp)
    n = d["nodes"]["g1"]
    ids = sorted(r.get("receipt_id") for r in n.get("receipts", [])
                 if r.get("receipt_id") in ("R-A", "R-B"))
    turns = int((n.get("budget") or {}).get("turns") or 0)
    res.append(("1b CLI：两份回收都在、预算两笔可对账",
                all(c == 0 for c, _ in outs) and ids == ["R-A", "R-B"] and turns == 2,
                f"ids={ids} turns={turns} exits={[c for c, _ in outs]}"))
    return res


# ── 门槛 2 ─────────────────────────────────────────────────────
def gate2(tmp: Path) -> list[tuple[str, bool, str]]:
    """两人争领 X → 只有一份当前授权。"""
    make_fixture(tmp, "g2")
    outs = run_parallel([
        [PY, str(tmp / "orchestrate.py"), "attempt-start", "g2", "--by", "agent-A"],
        [PY, str(tmp / "orchestrate.py"), "attempt-start", "g2", "--by", "agent-B"],
    ], tmp)
    codes = sorted(c for c, _ in outs)
    d = read_state(tmp)
    atts = d["nodes"]["g2"].get("attempts", [])
    active = [a for a in atts if a.get("status") == "active"]
    loser = [o for c, o in outs if c != 0]
    rejected_reason = bool(loser) and ("已有生效的执行权" in loser[0])
    return [("2 争领：恰有一个成功、账本只有一条 active",
             codes == [0, 5] and len(active) == 1 and rejected_reason,
             f"exits={codes} active={len(active)} "
             f"reason_ok={rejected_reason}")]


# ── 门槛 3 ─────────────────────────────────────────────────────
def gate3(tmp: Path) -> list[tuple[str, bool, str]]:
    """过期代次不能覆盖：旧件不能合入、不能解锁下游；当前候选仍是新一代。"""
    res: list[tuple[str, bool, str]] = []
    make_fixture(tmp, "g3")

    r = run(tmp, "attempt-start", "g3", "--by", "agent-A")
    st = tmp / "state.json"
    d = read_state(tmp)
    atts = d["nodes"]["g3"].get("attempts", [])
    first_ok = (r.returncode == 0 and len(atts) == 1 and atts[0].get("gen") == 1)

    # 让第 1 代租约过期（改临时副本，不是真账本）
    atts[0]["lease_until"] = "2000-01-01 00:00:00"
    st.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    r2 = run(tmp, "attempt-start", "g3", "--by", "agent-B")
    d = read_state(tmp)
    atts = d["nodes"]["g3"].get("attempts", [])
    att2 = [a for a in atts if a.get("gen") == 2]
    att1 = [a for a in atts if a.get("gen") == 1]
    gen_ok = (r2.returncode == 0 and len(att2) == 1
              and att2[0].get("status") == "active"
              and att1 and att1[0].get("status") == "expired")
    res.append(("3a 第 1 代过期、第 2 代获权（gen 递增 + 旧条标 expired）",
                first_ok and gen_ok,
                f"att1={(att1 or [{}])[0].get('status')} "
                f"att2={(att2 or [{}])[0].get('status')} "
                f"gen2={(att2 or [{}])[0].get('gen')}"))

    # 旧人（att-1）晚交一条 claim → 记为 stale
    r_old = run(tmp, "claim", "g3", "--attempt", "att-1",
                "--text", "门三 旧代次证据 gate3-old 登记",
                "--verify", "echo gate3-old", "--expect", "gate3-old")
    d = read_state(tmp)
    claims = d["nodes"]["g3"].get("claims", [])
    old_c = claims[-1] if claims else {}
    stale_ok = (r_old.returncode == 0 and old_c.get("stale") is True
                and old_c.get("gen") == 1)

    # 只有 stale 证据时 work-check --strict 必须 exit=13（旧件不能解锁下游）
    wc_old = run(tmp, "work-check", "g3", "--strict")
    stale_blocks = (wc_old.returncode == 13
                    and "过期代次" in (wc_old.stdout + wc_old.stderr))
    res.append(("3b 旧代次 claim 标 stale，work-check --strict 拒绝（exit 13）",
                stale_ok and stale_blocks,
                f"claim_exit={r_old.returncode} stale={old_c.get('stale')} "
                f"gen={old_c.get('gen')} workcheck={wc_old.returncode}"))

    # 当前代次（att-2）交一条 claim → 验收放行
    r_new = run(tmp, "claim", "g3", "--attempt", "att-2",
                "--text", "门三 当前代次证据 gate3-new 登记",
                "--verify", "echo gate3-new", "--expect", "gate3-new")
    d = read_state(tmp)
    new_c = (d["nodes"]["g3"].get("claims") or [{}])[-1]
    wc_new = run(tmp, "work-check", "g3", "--strict")
    res.append(("3c 当前代次 claim 有效，work-check --strict 放行（exit 0）",
                r_new.returncode == 0 and new_c.get("stale") is False
                and new_c.get("gen") == 2 and wc_new.returncode == 0,
                f"claim_exit={r_new.returncode} stale={new_c.get('stale')} "
                f"gen={new_c.get('gen')} workcheck={wc_new.returncode}"))
    return res


# ── 门槛 4 ─────────────────────────────────────────────────────
def gate4(tmp: Path) -> list[tuple[str, bool, str]]:
    """同一回收单重放只结算一次；同号异件明确冲突。"""
    res: list[tuple[str, bool, str]] = []
    make_fixture(tmp, "g4")
    js = json.dumps(RECEIPT_OK, ensure_ascii=False)

    codes = [run(tmp, "receipt", "g4", "--json", js, "--receipt-id", "R1").returncode
             for _ in range(3)]
    d = read_state(tmp)
    n = d["nodes"]["g4"]
    rs = n.get("receipts", [])
    turns = int((n.get("budget") or {}).get("turns") or 0)
    sha0 = rs[0].get("content_sha256") if rs else None
    res.append(("4a 同号同内容重放三次 → 1 条回执、1 轮预算",
                codes == [0, 0, 0] and len(rs) == 1 and turns == 1 and sha0,
                f"exits={codes} receipts={len(rs)} turns={turns} sha={sha0}"))

    # 同号异件：只改 budget.turns（会产生副作用的字段）
    rec2 = dict(RECEIPT_OK)
    rec2["budget"] = {"turns": 2, "tokens": 0}
    r = run(tmp, "receipt", "g4", "--json", json.dumps(rec2, ensure_ascii=False),
            "--receipt-id", "R1")
    d = read_state(tmp)
    n = d["nodes"]["g4"]
    rs2 = n.get("receipts", [])
    conflict_ok = (r.returncode == 2 and len(rs2) == 1
                   and rs2[0].get("content_sha256") == sha0)
    res.append(("4b 同号异件（只改 budget）→ 拒绝 exit 2，原摘要不变",
                conflict_ok,
                f"exit={r.returncode} receipts={len(rs2)} "
                f"sha_same={bool(rs2) and rs2[0].get('content_sha256') == sha0}"))

    # 边界（旧行为，明确记录而不是假装通过）：不带 --receipt-id 重放 3 次 → 3 份
    for _ in range(3):
        run(tmp, "receipt", "g4", "--json", js)
    d = read_state(tmp)
    n = d["nodes"]["g4"]
    rs3 = n.get("receipts", [])
    turns3 = int((n.get("budget") or {}).get("turns") or 0)
    res.append(("4c 边界：不带 --receipt-id 重放 3 次 → 3 份、3 轮（旧行为，不是幂等）",
                len(rs3) == 4 and turns3 == 4,
                f"receipts={len(rs3)} turns={turns3}（期望 4 / 4）"))
    return res


def main() -> int:
    keep = "--keep" in sys.argv[1:]
    for f in ("orchestrate.py", "ledger.py"):
        if not (SRC / f).exists():
            print(f"[环境] 找不到 {SRC / f}")
            return 2

    real_state = SRC / "state.json"
    before = md5(real_state) if real_state.exists() else None

    tmp = Path(tempfile.mkdtemp(prefix="acas-gates-"))
    for f in ("orchestrate.py", "ledger.py"):
        shutil.copy2(SRC / f, tmp / f)

    gates = [("门槛1 两份回收都在", gate1), ("门槛2 争领只有一个授权", gate2),
             ("门槛3 过期代次不能覆盖", gate3), ("门槛4 重放只结算一次", gate4)]
    results: list[tuple[str, bool, str]] = []
    try:
        for title, fn in gates:
            sub = tmp / title.split()[0]
            sub.mkdir(parents=True, exist_ok=True)
            for f in ("orchestrate.py", "ledger.py"):
                shutil.copy2(SRC / f, sub / f)
            results.extend(fn(sub))
    finally:
        if not keep:
            shutil.rmtree(tmp, ignore_errors=True)
        else:
            print(f"（临时目录保留：{tmp}）")

    print("# 四条准入门槛 · 可重跑验收\n")
    for name, ok, detail in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
        print(f"         {detail}")

    after = md5(real_state) if real_state.exists() else None
    untouched = (before == after)
    print()
    print(f"  真 state.json 未被触碰：{untouched}（md5 {before} → {after}）")

    failed = [r for r in results if not r[1]]
    print()
    if not untouched:
        print("  ✗ 真 state.json 的 md5 变了 —— 测试隔离被破坏，判失败")
        return 1
    if failed:
        print(f"  ✗ {len(failed)} 条未过（共 {len(results)} 条）")
        return 1
    print(f"  ✓ {len(results)}/{len(results)} 条通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
