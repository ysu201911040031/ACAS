#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ACAS · diagnose —— 把会话日志变成**可核对的事实表**。

设计原则（三次验证的结论）：

  **这一步只输出事实，不输出任何判断。**

  为什么不能加判断 —— 看这条判据被推翻两次的过程：

    v1  「空转 = assistant/message == 0」
         单日志实测：turn 13 有 32 次 assistant     → 推翻
    v2  「这条判据彻底废弃（50 轮 0 命中）」
         多日志实测：533 日志 / 3739 轮命中 176 次  → 推翻
    v3  「方向错，但组合条件可能对」
         抽查 176 个命中：**175 个是「用户刚发消息」**（seq 0..1 / 0s）
         → assistant==0 抓的是「刚开始」不是「卡住」
         → 正确方向：assistant==0 AND 时长>N AND tool==0
         → 但 3739 轮里满足三条的只有 1 个，**样本不足以定 N**

  **三次都是「拿当前样本的结论当普遍规律」。**
  包括「废弃」这个决定本身，也是基于 50 轮的过度结论。

  所以：**事实可以落盘，判据必须等人工核对案例。**

用法：
  python diagnose.py facts <日志>                   # 输出 Markdown 事实表
  python diagnose.py facts <日志> --json            # 输出 JSON
  python diagnose.py facts <日志> --out report.md   # 写文件
  python diagnose.py facts <日志> --format dsh      # 强制指定格式
  python diagnose.py probe                          # 查本机有哪些会话日志

支持格式（两种，靠结构特征自动识别）：
  · DSH        事件流，`data.turn` 划轮
  · WorkBuddy  消息流，`providerData.startsNewUserRequest` 划轮（走适配层）

  ⚠️ WorkBuddy 的轮界**不能**用 `role=user` —— 实测会把
     `conversation_history_summary` 这类压缩摘要误当成新请求（5 vs 7 轮）。

纯标准库，无第三方依赖（zstd 用 Python 3.14+ 的 compression.zstd）。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

# ── 日志格式常量（从真实日志实测得来，2026-12-07）
#
# 实测方法：统计每个顶层字段的「非空率」。
# 结果（2710 条事件）：
#     time                  2709/2710  100.0%   ← 真正可用的时间戳
#     seq                   2709/2710  100.0%
#     data                  2709/2710  100.0%
#     type                  2710/2710  100.0%
#     createdAt                1/2710    0.0%   ← **只有第 1 条有，其余全 None**
#
# ⚠️ 我第一版写的是 `createdAt`，因为它名字最像时间戳 —— **猜错了**。
#    正确做法是统计非空率，而不是按字段名猜。
FIELD_TIME = "time"
FIELD_TURN = "turn"
FIELD_STEP = "step"

# 备用时间字段（顶层 time 缺失时按顺序尝试）
FIELD_TIME_FALLBACK = ("createdAt", "timestamp", "ts")

# data 层的时间字段（毫秒级，用于更精确的耗时）
DATA_FIELD_STARTED = "startedAt"
DATA_FIELD_FINISHED = "finishedAt"

# 文件路径抽取。
#
# ⚠️ 2026-12-07 修过一个 bug：
#   旧版 `[A-Za-z0-9_\-./\\]+\.(?:ui|...)` 里字符类含 `.`，
#   导致 `.h` / `.cpp` / `-2026-11-30.md` 这种**纯扩展名碎片**也被当成文件。
#   实测输出里出现了 `.h`、`.ui`、`-2026-11-30.md` —— 全是垃圾。
#
# 新版要求**必须字母数字下划线开头**，并在 `_clean_name()` 里再滤一次。
FILE_RE = re.compile(
    r"[A-Za-z0-9_][A-Za-z0-9_\-./\\]*"
    r"\.(?:ui|cpp|h|hpp|c|py|md|json|jsonl|log|qss|txt|yaml|yml|toml|sh|bat|ps1)\b"
)

# 已知的「裸扩展名」黑名单（兜底）
_BARE_EXT = {
    f".{e}" for e in ("ui", "cpp", "h", "hpp", "c", "py", "md", "json",
                      "jsonl", "log", "qss", "txt", "yaml", "yml", "toml",
                      "sh", "bat", "ps1")
}


def _clean_name(raw: str) -> str | None:
    """把抽取到的原始串清洗成文件名。不是有效文件名则返回 None。"""
    s = raw.replace("\\\\", "/").replace("\\", "/")
    base = s.split("/")[-1].strip()
    if not base or base in _BARE_EXT:
        return None
    # 去掉开头不是字母数字的字符（如残留的 `-` `.` `/`）
    i = 0
    while i < len(base) and not (base[i].isalnum() or base[i] == "_"):
        i += 1
    base = base[i:]
    if len(base) < 4 or base in _BARE_EXT:
        return None
    # 必须真的以已知扩展名结尾
    if not any(base.lower().endswith(e) for e in _BARE_EXT):
        return None
    return base


# ───────────────────────────────────────────── 读日志

def read_log(path: Path) -> list[dict]:
    """读出 JSONL 事件列表。支持 zstd 压缩。"""
    if not path.exists():
        raise FileNotFoundError(f"日志不存在：{path}")

    suffix = "".join(path.suffixes[-2:]).lower()
    if suffix.endswith(".zstd") or path.suffix.lower() == ".zstd":
        raw = _decompress_zstd(path)
    else:
        raw = path.read_bytes()

    text = raw.decode("utf-8", errors="replace")
    events = []
    bad = 0
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            events.append(json.loads(line))
        except Exception:
            bad += 1
    if bad:
        print(f"[提示] {bad} 行无法解析为 JSON，已跳过", file=sys.stderr)
    return events


def _decompress_zstd(path: Path) -> bytes:
    """解 zstd。优先标准库 compression.zstd（Python 3.14+）。"""
    try:
        from compression import zstd  # type: ignore
    except ImportError:
        raise RuntimeError(
            "需要 Python 3.14+ 的 compression.zstd（标准库）。\n"
            "  低版本请装 zstandard，或用 `node` 兜底解压后传 .jsonl"
        ) from None

    raw = path.read_bytes()
    try:
        return zstd.decompress(raw)
    except Exception:
        # 兜底：逐帧扫（多帧文件）
        MAGIC = b"\x28\xb5\x2f\xfd"
        idx, i = [], 0
        while True:
            p = raw.find(MAGIC, i)
            if p < 0:
                break
            idx.append(p)
            i = p + 4
        if len(idx) <= 1:
            raise
        idx.append(len(raw))
        parts = []
        for k in range(len(idx) - 1):
            try:
                parts.append(zstd.decompress(raw[idx[k]:idx[k + 1]]))
            except Exception:
                pass
        return b"".join(parts)


# ───────────────────────────────────────────── 抽事实

def _get(d: object, *keys, default=None):
    """安全取嵌套字段。"""
    cur = d
    for k in keys:
        if isinstance(cur, dict):
            cur = cur.get(k)
        else:
            return default
        if cur is None:
            return default
    return cur


def _ts(v) -> float | None:
    """时间戳归一化成秒（float）。支持 epoch 数字 / ISO 字符串。"""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        # 毫秒 or 秒
        x = float(v)
        return x / 1000.0 if x > 1e11 else x
    if isinstance(v, str):
        s = v.strip().replace("Z", "+00:00")
        for fmt in (None, "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
            try:
                if fmt is None:
                    return datetime.fromisoformat(s).timestamp()
                return datetime.strptime(s, fmt).timestamp()
            except Exception:
                continue
    return None


def _fmt_time(sec: float | None) -> str:
    if sec is None:
        return "-"
    return datetime.fromtimestamp(sec).strftime("%H:%M:%S")


def _fmt_dur(sec: float | None) -> str:
    if sec is None:
        return "-"
    s = int(round(sec))
    if s < 60:
        return f"{s}s"
    m, s = divmod(s, 60)
    if m < 60:
        return f"{m}m{s:02d}s"
    h, m = divmod(m, 60)
    return f"{h}h{m:02d}m"


def detect_format(events: list[dict]) -> str:
    """判断日志格式。**靠结构特征，不靠文件名。**

    实测两种格式（2026-12-07）：

      DSH        顶层有 `time` + `type`，data 里有 `turn`，
                 事件类型如 `tool/call` / `assistant/message`
      WorkBuddy  顶层有 `timestamp`（100%）+ `type`，
                 **无 turn**，事件类型如 `function_call` / `message` / `reasoning`，
                 靠 `providerData.startsNewUserRequest` 划轮

    返回 "dsh" / "workbuddy" / "unknown"。
    """
    if not events:
        return "unknown"
    n = min(len(events), 200)
    sample = events[:n]

    # DSH 特征：data 层有 turn
    dsh_turn = sum(1 for e in sample
                   if isinstance(e.get("data"), dict)
                   and isinstance(e["data"].get("turn"), int))
    # WorkBuddy 特征：顶层 timestamp 且无 data.turn
    wb_ts = sum(1 for e in sample if isinstance(e.get("timestamp"), int))

    if dsh_turn >= max(1, n // 10):
        return "dsh"
    if wb_ts >= max(1, n // 2) and dsh_turn == 0:
        return "workbuddy"
    return "unknown"


def normalize_workbuddy(events: list[dict]) -> list[dict]:
    """把 WorkBuddy 消息流**转成 DSH 式事件流**，让下游只需一套逻辑。

    ⚠️ 这是**适配层**，不做任何判断，只做字段映射：

      WorkBuddy                          →  DSH 等价
      ---------------------------------  ---------------------------
      timestamp (int, 毫秒)              →  time
      type=function_call                 →  type=tool/call, data.name/arguments
      type=function_call_result          →  type=tool/result
      type=message & role=assistant      →  type=assistant/message
      type=message & role=user           →  type=user/message
      type=reasoning                     →  type=reasoning

      轮界：providerData.startsNewUserRequest == True → turn += 1
      （实测：5 轮，与 role=user 的 7 次不同 —— 后者会把
        `conversation_history_summary` 这类压缩摘要误当成新请求）

    **为什么用 startsNewUserRequest 而不是 role=user**：
    实测两组集合不同（5 vs 7），后者误报 2 次。**结构字段优于文本特征。**
    """
    # 找所有轮界
    bounds = []
    for i, e in enumerate(events):
        pd = e.get("providerData")
        if isinstance(pd, dict) and pd.get("startsNewUserRequest") is True:
            bounds.append(i)

    # 第 0 段（第一条 startsNewUserRequest 之前）也算一轮
    if not bounds or bounds[0] > 0:
        bounds = [0] + bounds

    # 行号 → turn 号
    turn_of = [1] * len(events)
    for k, start in enumerate(bounds):
        end = bounds[k + 1] if k + 1 < len(bounds) else len(events)
        for i in range(start, end):
            turn_of[i] = k + 1

    out = []
    for i, e in enumerate(events):
        ty = e.get("type") or ""
        ts = e.get("timestamp")

        # 事件类型映射
        if ty == "function_call":
            mapped = "tool/call"
        elif ty == "function_call_result":
            mapped = "tool/result"
        elif ty == "message":
            role = e.get("role") or ""
            if role == "assistant":
                mapped = "assistant/message"
            elif role == "user":
                mapped = "user/message"
            else:
                mapped = "message"
        elif ty == "reasoning":
            mapped = "reasoning"
        else:
            mapped = ty

        data = {"turn": turn_of[i]}

        if ty == "function_call":
            data["name"] = e.get("name")
            data["arguments"] = e.get("arguments")
        elif ty == "message":
            # 把 content 拼成文本，供文件路径抽取
            data["message"] = {"content": e.get("content")}
            data["role"] = e.get("role")
        elif ty == "function_call_result":
            data["name"] = e.get("name")
            data["output"] = e.get("output")

        out.append({
            "seq": i,
            "time": ts,
            "type": mapped,
            "data": data,
            "_raw": e,
        })
    return out


def _event_ts(ev: dict) -> float | None:
    """取事件时间戳（秒）。按 FIELD_TIME + 回退列表依次尝试。

    实测：顶层 `time` 非空率 100%，`createdAt` 只有第 1 条有。
    所以这里不能写死单一字段。
    """
    for k in (FIELD_TIME, *FIELD_TIME_FALLBACK):
        v = _ts(ev.get(k))
        if v is not None:
            return v
    # 再看 data 层
    d = ev.get("data")
    if isinstance(d, dict):
        for k in (DATA_FIELD_STARTED, DATA_FIELD_FINISHED):
            v = _ts(d.get(k))
            if v is not None:
                return v
    return None


def _step_sig(ev: dict) -> tuple[str, str]:
    """一个 tool/call 的签名：(工具名, 参数归一化后的 hash)。

    对应 nanobot CycleDetector 的 `(tool_name, args)`。
    **归一化只去掉空白和大小写，不做语义合并** —— 保守，宁可少判重复。
    """
    d = ev.get("data") or {}
    name = d.get("name") or ""
    args = str(d.get("arguments") or "")
    norm = " ".join(args.lower().split())
    h = hashlib.sha256(f"{name}|{norm}".encode()).hexdigest()[:12]
    return name, h


def _step_preview(ev: dict, limit=90) -> str:
    """参数预览（给报告用，不参与判定）。"""
    d = ev.get("data") or {}
    a = str(d.get("arguments") or "")
    a = " ".join(a.split())
    return a[:limit]


def find_repeats(steps: list[dict], max_same: int = 3,
                 pattern_min_len: int = 2, pattern_min_repeats: int = 2,
                 max_pattern_len: int = 6, window: int = 20) -> dict:
    """找重复动作。**判据完全照 nanobot CycleDetector，不做自己的解释。**

    两个策略（原文 `nanobot/agent/cycle_detector.py`）：
      ① Same call repetition:  相同 (tool_name, args) 出现 **> max_same** 次
      ② Pattern repetition:     长度 >= pattern_min_len 的连续片段
                                重复 >= pattern_min_repeats 次

    ⚠️ `window=20` 是**原文的滚动窗口**（`window_size: number of recent calls
    to track`），不是整轮。
    **2026-12-08 我第一版漏了这个，用整轮算，导致命中数从 1 涨到 24** ——
    偏离原文就会得到和参照实现不一样的结果，这本身就是 bug 的信号。

    返回 **原始事实**，不含「这是循环」这种判断：
      same:    [{tool, hash, count, preview}]        按 count 降序
      patterns:[{length, repeats, block:[tool名], first_pos}]
    """
    # 滚动窗口：只看最近 window 步
    w = steps[-window:] if len(steps) > window else steps

    same = []
    cnt = Counter(s["hash"] for s in w)
    for h, n in cnt.most_common():
        if n > max_same:
            first = next(s for s in w if s["hash"] == h)
            same.append({"tool": first["tool"], "hash": h,
                         "count": n, "preview": first["preview"]})

    patterns = []
    n_all = len(w)
    for L in range(pattern_min_len, max_pattern_len + 1):
        if n_all < L * pattern_min_repeats:
            break
        i = 0
        while i + L * pattern_min_repeats <= n_all:
            block = [s["hash"] for s in w[i:i + L]]
            reps = 1
            pos = i + L
            while pos + L <= n_all and [s["hash"] for s in w[pos:pos + L]] == block:
                reps += 1
                pos += L
            if reps >= pattern_min_repeats:
                names = [s["tool"] for s in w[i:i + L]]
                patterns.append({"length": L, "repeats": reps,
                                 "block": names, "first_pos": i})
                i = pos          # 跳过已匹配段，避免同一个重复被报多次
            else:
                i += 1

    # 去重：同一个 (length, first_pos) 只留 repeats 最大的
    seen = {}
    for p in patterns:
        k = (p["length"], p["first_pos"])
        if k not in seen or p["repeats"] > seen[k]["repeats"]:
            seen[k] = p
    patterns = sorted(seen.values(), key=lambda x: (-x["repeats"], -x["length"]))

    return {"same": same, "patterns": patterns,
            "window_used": len(w), "steps_total": len(steps)}


def per_turn_facts(events: list[dict]) -> list[dict]:
    """按 turn 聚合事实。**不做任何异常判断。**"""
    turns: dict[int, dict] = {}

    for ev in events:
        data = ev.get("data") or {}
        t = data.get(FIELD_TURN)
        if not isinstance(t, int):
            continue

        r = turns.setdefault(t, {
            "turn": t,
            "seq_min": None, "seq_max": None,
            "assistant": 0, "tool_call": 0, "tool_result": 0,
            "step_start": 0, "reasoning": 0,
            "tools": Counter(),
            "files": set(),
            "_steps": [],          # 工具调用序列（供循环检测，输出前删掉）
            "t_first": None, "t_last": None,
            "types": Counter(),
        })

        seq = ev.get("seq")
        if isinstance(seq, int):
            r["seq_min"] = seq if r["seq_min"] is None else min(r["seq_min"], seq)
            r["seq_max"] = seq if r["seq_max"] is None else max(r["seq_max"], seq)

        ts = _event_ts(ev)
        if ts is not None:
            r["t_first"] = ts if r["t_first"] is None else min(r["t_first"], ts)
            r["t_last"] = ts if r["t_last"] is None else max(r["t_last"], ts)

        ty = ev.get("type") or ""
        r["types"][ty] += 1
        if ty == "assistant/message":
            r["assistant"] += 1
            # 数 reasoning 段
            for part in (_get(data, "message", "content") or []):
                if isinstance(part, dict) and part.get("type") == "reasoning":
                    r["reasoning"] += 1
        elif ty == "tool/call":
            r["tool_call"] += 1
            name = data.get("name") or "?"
            r["tools"][name] += 1
            # 记一笔步序（供循环检测）；只存必要字段，避免内存爆
            nm, h = _step_sig(ev)
            r["_steps"].append({"tool": nm, "hash": h,
                                "preview": _step_preview(ev)})
            args = str(data.get("arguments") or "")
            for m in FILE_RE.findall(args):
                base = _clean_name(m)
                if base:
                    r["files"].add(base)
        elif ty == "tool/result":
            r["tool_result"] += 1
        elif ty == "step/start":
            r["step_start"] += 1
        elif ty == "reasoning":
            # WorkBuddy 的 reasoning 是**独立事件类型**，不嵌在 message 里。
            # DSH 的 reasoning 段在 message.content[] 里（上面已统计）。
            # 两种都归到同一个计数器，语义都是「思考段」。
            r["reasoning"] += 1

    out = []
    for t in sorted(turns):
        r = turns[t]
        dur = None
        if r["t_first"] is not None and r["t_last"] is not None:
            dur = r["t_last"] - r["t_first"]
        # 循环检测（动作级）—— 只报事实，不判断「是否卡住」
        rep = find_repeats(r["_steps"])
        out.append({
            "turn": t,
            "seq_min": r["seq_min"], "seq_max": r["seq_max"],
            "assistant": r["assistant"],
            "tool_call": r["tool_call"],
            "tool_result": r["tool_result"],
            "step_start": r["step_start"],
            "reasoning": r["reasoning"],
            "files_n": len(r["files"]),
            "files": sorted(r["files"]),
            "tools": dict(r["tools"].most_common()),
            "repeat_same_n": len(rep["same"]),
            "repeat_same": rep["same"][:6],
            "repeat_pattern_n": len(rep["patterns"]),
            "repeat_pattern": rep["patterns"][:4],
            "t_first": _fmt_time(r["t_first"]),
            "t_last": _fmt_time(r["t_last"]),
            "duration_s": None if dur is None else round(dur, 1),
            "duration_h": _fmt_dur(dur),
        })
    return out


def overview(events: list[dict], facts: list[dict], path: Path) -> dict:
    """整体事实（不含判断）。"""
    times = [_event_ts(e) for e in events]
    times = [x for x in times if x is not None]

    types = Counter(e.get("type") or "?" for e in events)

    return {
        "log_path": str(path),
        "log_bytes": path.stat().st_size,
        "events": len(events),
        "turns": len(facts),
        "seq_min": min((e.get("seq") for e in events if isinstance(e.get("seq"), int)),
                       default=None),
        "seq_max": max((e.get("seq") for e in events if isinstance(e.get("seq"), int)),
                       default=None),
        "t_start": _fmt_time(min(times)) if times else "-",
        "t_end": _fmt_time(max(times)) if times else "-",
        "duration_h": _fmt_dur((max(times) - min(times)) if times else None),
        "event_types": dict(types.most_common()),
        "tool_total": sum(f["tool_call"] for f in facts),
        "assistant_total": sum(f["assistant"] for f in facts),
        "files_total": len({x for f in facts for x in f["files"]}),
    }


# ───────────────────────────────────────────── 输出

def render_md(ov: dict, facts: list[dict]) -> str:
    L = []
    A = L.append
    A(f"# 会话日志事实表\n")
    A(f"> **只列事实，不含任何「异常/正常」判断。**")
    A(f"> 生成：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    A(f"> 来源：`{ov['log_path']}`\n")

    A("## 一、整体\n")
    A("| 项 | 值 |")
    A("|---|---|")
    A(f"| **日志格式** | **{ov.get('format', '?')}** |")
    A(f"| 日志大小 | {ov['log_bytes']:,} B |")
    A(f"| 事件数 | {ov['events']:,} |")
    A(f"| 轮次（turn） | {ov['turns']} |")
    A(f"| seq 范围 | {ov['seq_min']} .. {ov['seq_max']} |")
    A(f"| 时间范围 | {ov['t_start']} → {ov['t_end']}（{ov['duration_h']}）|")
    A(f"| assistant/message 总数 | {ov['assistant_total']:,} |")
    A(f"| tool/call 总数 | {ov['tool_total']:,} |")
    A(f"| 涉及文件（去重） | {ov['files_total']} |")
    A("")

    A("### 事件类型分布\n")
    A("| 类型 | 次数 |")
    A("|---|---:|")
    for k, v in ov["event_types"].items():
        A(f"| `{k}` | {v:,} |")
    A("")

    A("## 二、逐轮事实\n")
    A("| turn | seq 范围 | assistant | tool/call | step | reasoning | 文件数 | 起 | 止 | 时长 |")
    A("|---:|---|---:|---:|---:|---:|---:|---|---|---|")
    for f in facts:
        rng = f"{f['seq_min']}..{f['seq_max']}" if f["seq_min"] is not None else "-"
        A(f"| {f['turn']} | {rng} | {f['assistant']} | {f['tool_call']} | "
          f"{f['step_start']} | {f['reasoning']} | {f['files_n']} | "
          f"{f['t_first']} | {f['t_last']} | {f['duration_h']} |")
    A("")

    A("## 三、每轮工具分布\n")
    for f in facts:
        if not f["tools"]:
            A(f"- **turn {f['turn']}**：无 tool/call")
            continue
        top = "，".join(f"`{k}`×{v}" for k, v in list(f["tools"].items())[:6])
        more = "" if len(f["tools"]) <= 6 else f"（另 {len(f['tools']) - 6} 种）"
        A(f"- **turn {f['turn']}**：{top}{more}")
    A("")

    A("## 四、每轮涉及的文件（去重）\n")
    for f in facts:
        if not f["files"]:
            A(f"- **turn {f['turn']}**：无")
            continue
        names = "、".join(f"`{x}`" for x in f["files"][:12])
        more = "" if len(f["files"]) <= 12 else f" …另 {len(f['files']) - 12} 个"
        A(f"- **turn {f['turn']}**（{f['files_n']}）：{names}{more}")
    A("")

    A("---\n")
    A("## 本工具**没有**做的事（写在明处）\n")
    A("| 没做 | 为什么 |")
    A("|---|---|")
    A("| ~~判断哪一轮「空转」~~ | **判据已废弃**，见下节 |")
    A("| 判断结论有没有证据 | 属第二阶段，需要接 `state.json` 的 `claims` |")
    A("| 判断有没有越界 | 属第二阶段，需要 `allowed_paths` |")
    A("| 任何「建议」 | 事实表不谈建议 |")
    A("")

    A("## ⚠️ 「空转 = assistant==0」：方向是错的（533 日志 / 3739 轮验证）\n")
    A("**原判据**：`空转 = 某轮 assistant/message == 0`\n")
    A("**统计（2026-12-08，本机全部日志，两种格式）**：\n")
    A("| 项 | 值 |")
    A("|---|---:|")
    A("| 样本 | **533 日志 / 3739 轮** |")
    A("| `assistant == 0` 命中 | **176 轮（4.7%）** |")
    A("")
    A("**但命中率不是关键，命中内容才是** —— 抽查全部 176 个：\n")
    A("| 特征 | 个数 | 占比 |")
    A("|---|---:|---:|")
    A("| **只有用户消息（无 tool 无 reasoning）** | **175** | **99.4%** |")
    A("| 有 reasoning 但无 assistant | 1 | 0.6% |")
    A("")
    A("**绝大多数命中的 `seq 范围 = 0..1`、`时长 = 0s` —— 用户刚发消息，模型还没回。**\n")
    A("**所以 `assistant == 0` 抓的不是「卡住」，是「刚开始」。**\n")
    A("它无法区分这两种情况：\n")
    A("| 情况 | assistant | 时长 | 该报警吗 |")
    A("|---|---:|---|---|")
    A("| 用户刚提问，还没回 | 0 | 0s | ❌ 不该 |")
    A("| **跑了 4 小时零产出** | **0** | **4h01m** | **✅ 该** |")
    A("")
    A("**两者 assistant 都是 0，含义完全相反。**\n")
    A("### 正确方向：必须是组合条件\n")
    A("```python")
    A("# ❌ 错（方向错）")
    A("stuck = (turn.assistant == 0)")
    A("")
    A("# ✅ 对（三条同时成立）")
    A("stuck = (turn.assistant == 0          # 没产出")
    A("         and turn.duration_s > N * 60 # 且耗了很久（排除「刚提问」）")
    A("         and turn.tool_call == 0)     # 且连工具都没调（排除「重试循环」）")
    A("```")
    A("")
    A("**但本工具不实现它** —— 3739 轮里满足三条的只有 **1 个**（4h01m），"
      "样本不足以定 N。\n")
    A("### 慢轮的真实分布（供参考，不是判据）\n")
    A("| 慢轮（>10min）特征 | 个数 | 占比 |")
    A("|---|---:|---:|")
    A("| `assistant == 0` | 2 | 0.2% |")
    A("| `assistant >= 10` | 818 | 71.1% |")
    A("| 合计 | 1151 | — |")
    A("")
    A("**「慢 = 没产出」不成立** —— 慢轮里 71% 有 10 次以上 assistant。\n")
    A("### ⚠️ 「三分法」已废弃：判据层次错了（2026-12-08 15:40）\n")
    A("我曾设计三分法：干重活 / 重试循环 / 超时等待，"
      "判据是 `assistant<5 且 tool>=5`。\n")
    A("**用现成判据（nanobot CycleDetector）一跑就露了原型：**\n")
    A("| 判据 | 命中 | 占慢轮 |")
    A("|---|---:|---:|")
    A("| 我原来的 `assistant<5 且 tool>=5` | 115 | 9.9% |")
    A("| **nanobot 同 `(tool,args)` >3 次 或 模式重复** | **1** | **0.09%** |")
    A("")
    A("**我判为「重试循环」的 115 个里，真有重复的只有 1 个（0.9%）。**\n")
    A("**根因**：我用「一轮里工具调了几次」（**轮次级数量**）"
      "去猜「是不是在重复同一动作」（**动作级签名**）。")
    A("")
    A("这两种情况我的判据分不开：")
    A("")
    A("| 情况 | tool 次数 | 我判 | 实际 |")
    A("|---|---:|---|---|")
    A("| 调 10 次工具，**10 次都不一样** | 10 | 重试循环 | **正常多步任务** |")
    A("| 调 10 次工具，**全是同一个** | 10 | 重试循环 | **真重试** |")
    A("")
    A("**所以三分法是伪分类** —— 把「动作级」和「轮次级」两个维度硬塞进一个维度。\n")
    A("**正确拆法**：\n")
    A("| 问题 | 层级 | 判据 |")
    A("|---|---|---|")
    A("| 卡在重复动作 | **动作级** | 同 `(tool_name, args)` > 3 次，或 2 步模式重复≥2 次 |")
    A("| 长时间零产出 | **轮次级** | `assistant==0 AND 时长>N AND tool==0` |")
    A("")
    A("**本工具现在实现的是「动作级」那一半**（见下一节）；"
      "「轮次级」仍不实现（样本只 1 个）。\n")

    A("## 重复动作（**只报次数，不判断是否卡住**）\n")
    A("判据完全照 `nanobot CycleDetector`（HKUDS/nanobot PR#2271）：\n")
    A("| 策略 | 条件 |")
    A("|---|---|")
    A("| 同一动作重复 | 相同 `(tool_name, args)` 出现 **> 3 次** |")
    A("| 模式重复 | 长度 ≥2 的连续片段重复 **≥2 次** |")
    A("")
    A("**口径**：两者都只在**最近 20 步**的滚动窗口内统计（原文 `window_size=20`），"
      "不是整轮。\n")
    A("**⚠️ 本工具只输出「出现了几次 / 重复几轮」，"
      "不输出「这是卡住了」这种判断。**\n")
    A("理由：`>3 次` 这个阈值来自 nanobot 的默认值，"
      "**没有在真实数据上标定过**。"
      "同一动作出现 4 次可能是卡住，也可能是正常的多轮验证。"
      "**本工具不下这个结论。**\n")

    rep_turns = [f for f in facts
                 if f.get("repeat_same_n") or f.get("repeat_pattern_n")]
    A(f"### 汇总：{len(rep_turns)} / {len(facts)} 轮出现重复\n")
    if rep_turns:
        A("| turn | 时长 | tool | 同动作超3次 | 模式重复 |")
        A("|---:|---|---:|---:|---:|")
        for f in rep_turns:
            A(f"| {f['turn']} | {f['duration_h']} | {f['tool_call']} | "
              f"{f['repeat_same_n']} | {f['repeat_pattern_n']} |")
        A("")

        A("### 明细\n")
        for f in rep_turns[:12]:
            A(f"**turn {f['turn']}**　时长 {f['duration_h']}　"
              f"tool {f['tool_call']}")
            A("")
            if f["repeat_same"]:
                A("同动作超 3 次：")
                for s in f["repeat_same"]:
                    A(f"- `{s['tool']}` × **{s['count']}**　参数 `{s['preview']}`")
                A("")
            if f["repeat_pattern"]:
                A("模式重复：")
                for p in f["repeat_pattern"]:
                    blk = " → ".join(f"`{x}`" for x in p["block"])
                    A(f"- {p['length']} 步模式重复 **{p['repeats']}** 次：{blk}")
                A("")
    else:
        A("（无）")
        A("")

    A("---\n")
    A("## 支持的日志格式（两种）\n")
    A("| 格式 | 支持 | 轮次怎么切 |")
    A("|---|---|---|")
    A("| **DSH**（`~/.dsh/sessions/**/session.v4.jsonl.zstd`）| ✅ | `data.turn` 字段 |")
    A("| **WorkBuddy**（`~/.workbuddy/projects/**/*.jsonl`）| ✅ | "
      "`providerData.startsNewUserRequest` 划轮（适配层转换）|")
    A("")
    A("### 两种格式的差异（实测）\n")
    A("| 项 | DSH | WorkBuddy |")
    A("|---|---|---|")
    A("| 轮次字段 | `data.turn` | **无** → 用 `startsNewUserRequest` |")
    A("| 时间字段 | `time` | `timestamp` |")
    A("| 结构 | 事件流 | **消息流**（`role` / `content`）|")
    A("| 工具调用 | `tool/call` | `function_call` |")
    A("| 助手消息 | `assistant/message` | `message` + `role=assistant` |")
    A("")
    A("**WorkBuddy 走适配层**：`normalize_workbuddy()` 把消息流映射成 DSH 式事件流，"
      "下游只一套逻辑。**适配层不做判断，只做字段映射。**\n")
    A("**为什么用 `startsNewUserRequest` 而不是 `role=user`**："
      "实测两者集合不同（5 vs 7）—— 后者会把 `conversation_history_summary` "
      "这类压缩摘要误当成新请求。**结构字段优于文本特征。**\n")
    A("格式识别靠**结构特征**（`data.turn` / `timestamp`），不靠文件名。"
      "也可用 `--format dsh|workbuddy` 强制指定。\n")
    return "\n".join(L)


def cmd_facts(a) -> int:
    path = Path(a.log)
    try:
        events = read_log(path)
    except Exception as e:
        print(f"[错误] 读取失败：{type(e).__name__}: {e}", file=sys.stderr)
        return 4

    if not events:
        print(f"[错误] 日志里没有可解析的事件：{path}", file=sys.stderr)
        return 4

    # 格式识别 + 适配（WorkBuddy 消息流 → DSH 式事件流）
    fmt = detect_format(events)
    if a.format and a.format != "auto":
        fmt = a.format
    if fmt == "workbuddy":
        events = normalize_workbuddy(events)
    elif fmt == "unknown":
        print(f"[错误] 无法识别日志格式：{path}\n"
              f"  顶层字段样例：{sorted(events[0].keys())}\n"
              f"  支持 DSH（data.turn）与 WorkBuddy（timestamp + startsNewUserRequest）",
              file=sys.stderr)
        return 5

    facts = per_turn_facts(events)
    if not facts:
        print(f"[错误] 没有任何事件带 `{FIELD_TURN}` 字段，"
              f"可能不是受支持的会话日志格式", file=sys.stderr)
        return 5

    ov = overview(events, facts, path)
    ov["format"] = fmt

    if a.json:
        out = json.dumps({"overview": ov, "turns": facts},
                         ensure_ascii=False, indent=2)
    else:
        out = render_md(ov, facts)

    if a.out:
        Path(a.out).write_text(out, encoding="utf-8", newline="\n")
        print(f"[完成] 写入 {a.out}")
        print(f"  格式 {fmt} / 轮次 {len(facts)} / 事件 {len(events):,} / "
              f"assistant {ov['assistant_total']:,} / tool {ov['tool_total']:,}")
    else:
        print(out)
    return 0


def cmd_probe(a) -> int:
    """列出本机可能的会话日志位置（只读）。"""
    roots = [
        Path.home() / ".dsh" / "sessions",
        Path.home() / ".workbuddy" / "projects",
    ]
    print("# 本机会话日志（只读探测）\n")
    found = 0
    for root in roots:
        if not root.exists():
            print(f"- `{root}` —— 不存在")
            continue
        files = sorted(root.rglob("*.zstd"), key=lambda p: -p.stat().st_mtime)[:6]
        files += sorted(root.rglob("*.jsonl"), key=lambda p: -p.stat().st_mtime)[:6]
        if not files:
            print(f"- `{root}` —— 无日志")
            continue
        print(f"\n## `{root}`\n")
        for f in files:
            mt = datetime.fromtimestamp(f.stat().st_mtime).strftime("%m-%d %H:%M")
            print(f"- `{f}`\n  {f.stat().st_size:,} B · {mt}")
            found += 1
    print(f"\n共 {found} 个候选（按修改时间倒序，各取前 6）")
    return 0 if found else 3


def main() -> int:
    ap = argparse.ArgumentParser(
        prog="diagnose",
        description="ACAS diagnose —— 会话日志事实表（只出事实，不做判断）")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("facts", help="把日志变成事实表")
    p.add_argument("log", help="会话日志路径（.jsonl / .jsonl.zstd / .zstd）")
    p.add_argument("--json", action="store_true", help="输出 JSON 而非 Markdown")
    p.add_argument("--out", default=None, help="写入文件而不是打印")
    p.add_argument("--format", default="auto",
                   choices=("auto", "dsh", "workbuddy"),
                   help="日志格式（默认自动识别）")
    p.set_defaults(fn=cmd_facts)

    p2 = sub.add_parser("probe", help="探测本机有哪些会话日志")
    p2.set_defaults(fn=cmd_probe)

    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
