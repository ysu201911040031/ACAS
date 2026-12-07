#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ACAS · diagnose —— 把会话日志变成**可核对的事实表**。

设计原则（来自 2026-12-07 的可行性验证）：

  **这一步只输出事实，不输出任何判断。**

  为什么：我曾设计「空转 = 某轮 assistant/message == 0」，
  实测发现 turn 13 有 32 次 assistant/message —— 判据是错的。
  如果先写判断逻辑，会造出一个永远报 0 条的空转检测器，
  然后以为「ACAS 没有空转问题」。**那比不做更糟。**

  所以顺序是：**先证明能测，再谈判断。**

用法：
  python diagnose.py facts <日志>                   # 输出 Markdown 事实表
  python diagnose.py facts <日志> --json            # 输出 JSON
  python diagnose.py facts <日志> --out report.md   # 写文件
  python diagnose.py probe                          # 查本机有哪些会话日志

支持格式：
  · .jsonl            直接读
  · .jsonl.zstd       Python 3.14+ 的 compression.zstd（一次解压即可，实测可用）
  · .zstd             同上

纯标准库，无第三方依赖。
"""
from __future__ import annotations

import argparse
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

FILE_RE = re.compile(
    r"[A-Za-z0-9_\-./\\]+\.(?:ui|cpp|h|hpp|c|py|md|json|jsonl|log|qss|txt|yaml|yml|toml|sh|bat|ps1)\b"
)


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
            args = str(data.get("arguments") or "")
            for m in FILE_RE.findall(args):
                base = m.replace("\\\\", "/").replace("\\", "/").split("/")[-1]
                if base:
                    r["files"].add(base)
        elif ty == "tool/result":
            r["tool_result"] += 1
        elif ty == "step/start":
            r["step_start"] += 1

    out = []
    for t in sorted(turns):
        r = turns[t]
        dur = None
        if r["t_first"] is not None and r["t_last"] is not None:
            dur = r["t_last"] - r["t_first"]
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
    A("| 判断哪一轮「空转」 | 判据未经真实数据验证。曾设计「`assistant/message == 0` = 空转」，"
      "实测某轮有 32 次 assistant/message —— **判据是错的** |")
    A("| 判断结论有没有证据 | 属第二阶段，需要接 `state.json` 的 `claims` |")
    A("| 判断有没有越界 | 属第二阶段，需要 `allowed_paths` |")
    A("| 任何「建议」 | 事实表不谈建议 |")
    A("")
    A("**下一步（需另批）**：等判据被真实数据验证后，再加判断层。")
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

    facts = per_turn_facts(events)
    if not facts:
        print(f"[错误] 没有任何事件带 `{FIELD_TURN}` 字段，"
              f"可能不是受支持的会话日志格式", file=sys.stderr)
        return 5

    ov = overview(events, facts, path)

    if a.json:
        out = json.dumps({"overview": ov, "turns": facts},
                         ensure_ascii=False, indent=2)
    else:
        out = render_md(ov, facts)

    if a.out:
        Path(a.out).write_text(out, encoding="utf-8", newline="\n")
        print(f"[完成] 写入 {a.out}")
        print(f"  轮次 {len(facts)} / 事件 {len(events):,} / "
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
    p.set_defaults(fn=cmd_facts)

    p2 = sub.add_parser("probe", help="探测本机有哪些会话日志")
    p2.set_defaults(fn=cmd_probe)

    a = ap.parse_args()
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
