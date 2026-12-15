#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agent_audit.py —— 检测 agent 是否在偷懒

不只看"完成没完成"，看四类偷懒信号：

  1. 空转：turn/step 在涨，但 tool/call 数不涨 → 在自言自语
  2. 摆烂：只读不写，且已过 N 步 → 该动手了还在读
  3. 假完工：turn/end 说 completed，但产物为空或极短
  4. 死等：mtime 不动 + 最后事件不是 approval/asked → 真卡死

用法：
    python agent_audit.py                    # 单次快照
    python agent_audit.py --watch 60         # 每 60 秒一轮，持续输出
    python agent_audit.py --json             # 机器可读
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

SESSIONS = Path(os.path.expanduser("~")) / ".dsh" / "sessions" / "--H-agent-ACAS--"
CACHE = Path(os.path.expanduser("~")) / ".dsh" / "storages" / "session_projcache" / "sessions"

# 告警阈值（可调）
THRESH_IDLE_DEAD = 8.0       # 分钟：无写入超过这么久 + 不是等审批 = 可疑
THRESH_READONLY_STEPS = 20   # 步：只读不写，超过这个数开始关注
THRESH_READONLY_HARD = 45    # 步：只读不写的硬上限，超过就是拖沓
THRESH_EMPTY_RESULT = 500    # 字符：说完成但正文少于这么多 = 假完工
THRESH_STALL_TURNS = 3       # 轮：连续这么多轮无 tool/call = 空转
THRESH_IDLE_ORPHAN = 30.0    # 分钟：非活跃会话空闲超此值 = 闲置待处置（用户 2026-12-15 要求）
THRESH_CTX_COMPACT = 80.0    # %：上下文占用达此值 → 必须压缩（用户 2026-12-15 明确要求）
THRESH_CTX_WARN = 60.0       # %：预警线


def zstd_lines(p: Path):
    from compression import zstd
    with zstd.open(str(p), "rt", encoding="utf-8") as f:
        for line in f:
            yield line


def check_expect(exp: dict) -> tuple[bool, str]:
    """返回 (是否满足, 说明)。用于抓「假完工」。"""
    if not exp or exp.get("type") in (None, "none"):
        return True, ""
    typ = exp.get("type")
    if typ == "git_dirty":
        repo = exp.get("repo")
        want = exp.get("paths") or []
        import subprocess
        try:
            r = subprocess.run(["git", "-C", repo, "status", "--porcelain"],
                               capture_output=True, text=True, timeout=15)
            lines = [x for x in (r.stdout or "").splitlines() if x.strip()]
            for w in want:
                if any(w.replace("\\", "/") in x.replace("\\", "/") for x in lines):
                    return True, "%s 有未提交改动" % w
            return False, "预期 %s 有改动，实际 git status 无" % (want or "工作区")
        except Exception as e:
            return True, "git 检查失败(%s)，跳过" % type(e).__name__
    if typ == "file_exists":
        f = Path(exp.get("path"))
        if f.exists() and f.stat().st_size > 200:
            return True, "%s 已产出 %d 字节" % (f.name, f.stat().st_size)
        return False, "预期 %s 未产出或过小" % f.name
    return True, ""


def audit_one(name: str, sid: str, expect: dict | None = None, kind: str = "unknown") -> dict:
    p = SESSIONS / ("session-" + sid) / "session.v4.jsonl.zstd"
    c = CACHE / ("session-" + sid + ".json")
    out = {"name": name, "sid": sid[:8], "ok": False}

    if not p.exists():
        out["error"] = "会话文件不存在"
        return out
    try:
        d = json.loads(c.read_text(encoding="utf-8"))
        rows = d["record"]["rows"]
        st = rows["sessionStats"]["val"]
        tb = rows["turnBoundary"]["val"]
    except Exception as e:
        out["error"] = "缓存读失败: %s" % e
        return out

    ev = 0
    tools = 0
    apps = 0
    writes = 0
    call_sigs = []
    last_type = None
    turn_end_reason = None
    turns_with_tools = set()
    for line in zstd_lines(p):
        ev += 1
        if '"tool/call"' in line:
            tools += 1
            try:
                e = json.loads(line)
                turns_with_tools.add(e.get("data", {}).get("turn"))
                call_sigs.append(hash(str(e.get("data", {}).get("arguments", ""))))
            except Exception:
                pass
        if '"approval/asked"' in line:
            apps += 1
        if any(k in line for k in ('"write"', '"edit"', '"apply_patch"', '"str_replace"')):
            if '"tool/call"' in line:
                writes += 1
        try:
            e = json.loads(line)
            last_type = e.get("type") or last_type
            if e.get("type") == "turn/end":
                turn_end_reason = e.get("data", {}).get("reason")
        except Exception:
            pass

    # 最近连续相同的工具调用次数（真摆烂信号）
    reading_same = 0
    for i in range(len(call_sigs) - 1, 0, -1):
        if call_sigs[i] == call_sigs[i - 1]:
            reading_same += 1
        else:
            break

    # 上下文占用（用户要求：到 80% 必须压缩）
    ctx_pct = 0.0
    ctx_surface = 0
    ctx_window = 0
    try:
        cc = json.loads(c.read_text(encoding="utf-8"))["record"]["rows"]
        cb = (cc.get("contextBreakdown") or {}).get("val") or {}
        cp2 = (cc.get("contextPressure") or {}).get("val") or {}
        ctx_surface = cb.get("surfaceTokens") or cp2.get("surfaceTokens") or 0
        ctx_window = cp2.get("contextWindow") or 0
        if ctx_window:
            ctx_pct = ctx_surface / ctx_window * 100
    except Exception:
        pass

    mt = datetime.fromtimestamp(os.path.getmtime(p))
    idle = (datetime.now() - mt).total_seconds() / 60

    out.update({
        "ok": True,
        "turn": tb.get("lastTurn"),
        "open_turn": tb.get("openTurnStartSeq"),
        "steps": st.get("steps"),
        "events": ev,
        "tools": tools,
        "approvals": apps,
        "writes": writes,
        "last_event": last_type,
        "same_calls": reading_same,
        "ctx_pct": round(ctx_pct, 1),
        "ctx_surface": ctx_surface,
        "ctx_window": ctx_window,
        "idle_min": round(idle, 1),
        "mtime": mt.strftime("%H:%M:%S"),
        "turn_end": json.dumps(turn_end_reason, ensure_ascii=False)[:160] if turn_end_reason else None,
    })

    # ── 四类偷懒判定
    alarms = []
    running = tb.get("openTurnStartSeq") is not None

    # 1. 死等
    if idle > THRESH_IDLE_DEAD and running and last_type != "approval/asked":
        alarms.append("死等：%.0f 分钟无写入，最后事件 %s（不是等审批）" % (idle, last_type))

    # 2. 摆烂（只读不写）
    #
    # ⚠️ 这条第一版判定错了：甲 27 步零写被判「摆烂」，
    # 但它的动作序列是「验证基线 → 读 work-check → 读 contract-draft → 读 argparse」，
    # 这是**正常的准备工作**，不是偷懒。
    #
    # 修正：加"有进展"信号 —— 工具调用描述里出现新的不同内容，说明它在推进；
    # 如果连续多次调用**完全相同**的指令，才是真摆烂。
    steps = st.get("steps") or 0
    if writes == 0 and steps >= THRESH_READONLY_STEPS and running:
        if reading_same:
            alarms.append("摆烂：%d 步零写，且最近 %d 次工具调用完全相同" % (steps, reading_same))
        elif steps >= THRESH_READONLY_HARD and kind == "code":
            # 只有"改代码"类任务，读太多才算拖沓。
            # 审核/调研类任务本来就该多读少写，不判。
            alarms.append("拖沓：%d 步零写（读了很多，但还没动手）" % steps)

    # 3. 空转（工具调用占比过低）
    if ev > 100 and tools == 0 and running:
        alarms.append("空转：%d 事件但零工具调用" % ev)

    # 4. 假完工
    if not running and last_type == "turn/end" and turn_end_reason:
        kind = turn_end_reason.get("kind") if isinstance(turn_end_reason, dict) else None
        if kind == "completed" and ev < 50:
            alarms.append("假完工：声称 completed，但只有 %d 事件" % ev)

    # 5. 等审批（这是「要人去点」，不是偷懒，但要报出来）
    if last_type == "approval/asked":
        alarms.append("★ 卡审批：需要人去点「允许一次」（不是偷懒，但会无限停）")

    # 上下文占用告警（独立于偷懒判定）
    if ctx_pct >= THRESH_CTX_COMPACT:
        alarms.append("★ 上下文 %.1f%%（≥%d%%）→ 必须压缩" % (ctx_pct, THRESH_CTX_COMPACT))
    elif ctx_pct >= THRESH_CTX_WARN:
        alarms.append("上下文 %.1f%%（预警线 %d%%）" % (ctx_pct, THRESH_CTX_WARN))

    # ── 预期产出核对（抓「假完工」）
    exp_ok, exp_msg = check_expect(expect or {})
    out["expect_ok"] = exp_ok
    out["expect_msg"] = exp_msg

    # ── 状态判定（顺序很重要）
    #
    # 踩过的坑：第一版只看 alarms，结果「已完成的会话」被标成「正常」，
    # 与「还在跑但健康」混在一起，看不出谁需要管。
    kind = None
    if isinstance(turn_end_reason, dict):
        kind = turn_end_reason.get("kind")

    if not running:
        # 闲置告警：已结束但没人处置的会话
        # 用户 2026-12-15 00:49 明确指出「有些对话已经空闲一个小时了」
        if idle > THRESH_IDLE_ORPHAN:
            alarms.append("闲置 %.0f 分钟未处置（已完成但没归档或没派新活）" % idle)
        if kind == "error":
            err = str(turn_end_reason.get("error", {}).get("code", ""))[:20]
            out["status"] = "已中断"
            if err:
                alarms.append("结束原因是 error（%s），不是 completed" % err)
        elif kind == "completed":
            if idle > THRESH_IDLE_ORPHAN:
                out["status"] = "闲置"
            elif not exp_ok:
                out["status"] = "假完工"
                alarms.append("假完工：声称 completed，但 %s" % exp_msg)
            else:
                out["status"] = "已完成"
        else:
            out["status"] = "已结束"
    elif any(a.startswith("★") for a in alarms):
        out["status"] = "待干预"
    elif alarms:
        out["status"] = "偷懒"
    else:
        out["status"] = "在干"

    out["alarms"] = alarms
    return out


def render(results):
    print("=" * 108)
    print("Agent 审计 · %s" % datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    print("=" * 108)
    print("%-24s %-5s %-4s %-5s %-5s %-6s %-8s %s" %
          ("模型|标题", "turn", "步", "工具", "写", "ctx%", "最后活动", "判定"))
    print("-" * 108)
    for r in results:
        if not r.get("ok"):
            print("%-22s ERROR: %s" % (r["name"], r.get("error")))
            continue
        flag = {"已完成": "✓ ", "已中断": "× ", "已结束": "- ", "在干": "→ ", "偷懒": "!!", "待干预": "**", "假完工": "XX", "闲置": "··"}.get(r["status"], "  ")
        print("%s %-22s %-5s %-4s %-5s %-5s %-6s %-8s [%s] %.0f分前" % (
            flag, r["name"][:22], r["turn"], r["steps"], r["tools"], r["writes"],
            r.get("ctx_pct", 0), r["mtime"], r["status"], r["idle_min"]))
        for a in r["alarms"]:
            print("       └─ %s" % a)
    print()

    bad = [r for r in results if r.get("status") in ("偷懒", "待干预")]
    warn = [r for r in results if r.get("status") == "待干预"]
    print("汇总：%d 个 · 在干 %d · 已完成 %d · 偷懒/待干预 %d · 中断 %d · 闲置 %d" % (
        len(results),
        sum(1 for r in results if r.get("status")=="在干"),
        sum(1 for r in results if r.get("status")=="已完成"),
        len(bad),
        sum(1 for r in results if r.get("status")=="已中断"),
        sum(1 for r in results if r.get("status")=="闲置")))
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="检测 agent 是否在偷懒")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--watch", type=int, default=0, help="每 N 秒重复一轮")
    ap.add_argument("--once", action="store_true", help="只跑一次（默认）")
    a = ap.parse_args()

    targets = []
    tf = Path(__file__).resolve().parent / "targets.json"
    if tf.exists():
        targets = list(json.loads(tf.read_text(encoding="utf-8")).items())
    else:
        print("缺 targets.json", file=sys.stderr)
        return 2

    while True:
        parsed = []
        for k, v in targets:
            if isinstance(v, dict):
                parsed.append((k, v.get("sid"), v.get("expect"), v.get("kind","unknown")))
            else:
                parsed.append((k, v, None, "unknown"))
        results = [audit_one(n, s, e, kd) for n, s, e, kd in parsed]
        if a.json:
            print(json.dumps(results, ensure_ascii=False, indent=2))
            rc = 1 if any(r.get("status") == "偷懒" for r in results) else 0
        else:
            rc = render(results)
        if not a.watch:
            return rc
        time.sleep(a.watch)


if __name__ == "__main__":
    sys.exit(main())
