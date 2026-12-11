# -*- coding: utf-8 -*-
"""diagnose.py 的验收测试。

原则：**每条断言都必须能真跑、能真到预期值。**
不写「应该可以」。

⚠️ 2026-12-11 隐私修正：
    原来这里硬编码了「用户主目录 .dsh/sessions/<项目>/session-<UUID>/...」，
    会把**本机用户名 + 内部会话 UUID** 带进公开仓库。
    改成**自动探测最新的一个会话**，找不到就跳过 —— 行为与原来一致（原本也是 exists() 才跑）。
    可用环境变量 `ACAS_TEST_LOG` 显式指定。
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# 项目根：从本文件位置往上推，不写死盘符
R = Path(__file__).resolve().parents[2]
S = R / "05-metrics" / "scripts" / "diagnose.py"


def _find_real_log() -> Path:
    """找一个真实会话日志用于测试。找不到就返回一个不存在的路径（测试会跳过）。

    优先级：① 环境变量 ACAS_TEST_LOG ② ~/.dsh 下最新的 session.v4.jsonl.zstd
    """
    env = os.environ.get("ACAS_TEST_LOG")
    if env:
        return Path(env)
    dsh = Path.home() / ".dsh" / "sessions"
    if not dsh.is_dir():
        return dsh / "__none__"
    cands = sorted(dsh.rglob("session.v4.jsonl.zstd"),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    return cands[0] if cands else dsh / "__none__"


REAL = _find_real_log()

ok = total = 0


def chk(tag, want, got):
    global ok, total
    total += 1
    good = want == got
    ok += good
    print(f"  {'OK' if good else 'NO'}  {tag:56} 期望{want} 实际{got}")


def run(*a):
    return subprocess.run([sys.executable, str(S), *a],
                          capture_output=True, text=True, encoding="utf-8",
                          errors="replace")


print("=" * 84)
print("① 语法与帮助")
print("=" * 84)
r = run("--help")
chk("--help → exit=0", 0, r.returncode)
chk("有 facts 子命令", True, "facts" in r.stdout)
chk("有 probe 子命令", True, "probe" in r.stdout)

print()
print("=" * 84)
print("② probe（只读探测）")
print("=" * 84)
r = run("probe")
chk("probe → exit=0", 0, r.returncode)
chk("列出了日志路径", True, ".zstd" in r.stdout or ".jsonl" in r.stdout)

print()
print("=" * 84)
print("③ 真实日志：核心事实必须对上")
print("=" * 84)
# ⚠️ 这一段有**固定值断言**（13 轮 / 2710 事件 / 299 assistant / 286 tool），
#    它们只对一个特定会话成立（2026-12-07 18:13 那次）。
#    所以必须**先核对日志指纹**，不是那个会话就整段跳过 ——
#    否则换个日志就会报「NO」，看起来像代码坏了，实际是断言绑定了具体数据。
#
# 2026-12-11 隐私修正：原来硬编码路径 + 硬编码 UUID，
# 现在改成自动探测；但探测到的可能是别的会话，所以加指纹校验。
FINGERPRINT = {"turns": 13, "events": 2710,
               "assistant": 299, "tool": 286}

if not REAL.exists():
    print(f"  [跳过] 真实日志不在：{REAL}")
else:
    tmp = Path(tempfile.mkdtemp(prefix="diag_"))
    out_md = tmp / "facts.md"
    out_js = tmp / "facts.json"
    r = run("facts", str(REAL), "--out", str(out_md))
    chk("facts → exit=0", 0, r.returncode)
    chk("生成 md", True, out_md.exists())

    r = run("facts", str(REAL), "--json")
    chk("--json → exit=0", 0, r.returncode)
    d = json.loads(r.stdout)
    ov = d["overview"]
    turns = d["turns"]

    # ── 先判是不是那个"基准会话"
    is_baseline = (len(turns) == FINGERPRINT["turns"]
                   and ov["events"] == FINGERPRINT["events"])
    if not is_baseline:
        print(f"  [跳过固定值断言] 探测到的不是基准会话")
        print(f"      探测到：{len(turns)} 轮 / {ov['events']} 事件")
        print(f"      基准值：{FINGERPRINT['turns']} 轮 / {FINGERPRINT['events']} 事件")
        print(f"      要跑固定值断言，请设 ACAS_TEST_LOG 指向基准会话")
    else:
        # 这些数字是 2026-12-07 18:13 实测值，可直接复核
        chk("轮次数 = 13", 13, len(turns))
        chk("事件数 = 2710", 2710, ov["events"])
        chk("assistant 总数 = 299", 299, ov["assistant_total"])
        chk("tool/call 总数 = 286", 286, ov["tool_total"])

    # 时间戳必须真的解析出来（不是全落到一个时刻）—— 这条与具体日志无关，总是跑
    chk("时间范围不是 0s", True, ov["duration_h"] != "0s")
    chk("时间范围含 h（9h19m）", True, "h" in ov["duration_h"])

    # turn 13 的 35 分钟是本次最重要的对照点 —— **只在基准会话上跑**
    if is_baseline:
        t13 = next((t for t in turns if t["turn"] == 13), None)
        chk("turn 13 存在", True, t13 is not None)
        if t13:
            chk("turn 13 assistant = 32（**不是 0**）", 32, t13["assistant"])
            chk("turn 13 tool/call = 31", 31, t13["tool_call"])
            chk("turn 13 时长 > 30 分钟", True, (t13["duration_s"] or 0) > 1800)

        print()
        print("  ⚠ 关键对照：如果当初按「assistant==0 = 空转」实现，")
        print("     turn 13 会被判为「有产出」而漏掉它 35 分钟的耗时。")

    print()
    print("=" * 84)
    print("③b 文件清单不许有碎片（回归测试）")
    print("=" * 84)
    # 2026-12-07 修过的 bug：正则字符类含 `.`，导致 `.h` / `.cpp` /
    # `-2026-11-30.md` 这种纯扩展名碎片被当成文件名。
    BARE = {".ui", ".cpp", ".h", ".hpp", ".c", ".py", ".md", ".json",
            ".jsonl", ".log", ".qss", ".txt", ".yaml", ".yml", ".toml",
            ".sh", ".bat", ".ps1"}
    all_files = [x for t in turns for x in t["files"]]
    frag = [x for x in all_files if x in BARE]
    chk("无纯扩展名碎片", 0, len(frag))
    if frag:
        print(f"       碎片样例: {frag[:8]}")

    frag2 = [x for x in all_files if x.startswith(("-", ".", "/", "\\"))]
    chk("无非法开头碎片", 0, len(frag2))
    if frag2:
        print(f"       样例: {frag2[:8]}")

    short = [x for x in all_files if len(x) < 4]
    chk("无过短文件名（<4 字符）", 0, len(short))
    if short:
        print(f"       样例: {short[:8]}")

    print()
    print("=" * 84)
    print("④ 只出事实，不出现判断词")
    print("=" * 84)
    md = out_md.read_text(encoding="utf-8")
    # 去掉声明段（那里会写「不含异常判断」，本身是否定式表述）
    body = md.split("## 本工具**没有**做的事")[0]
    # 也去掉表头声明行
    body = "\n".join(l for l in body.splitlines()
                     if "不含任何" not in l and "判断" not in l)
    for w in ("空转", "有问题", "不正常", "建议"):
        chk(f"正文不出现「{w}」", False, w in body)
    # 「异常」只在「异常/正常」这种对照表述里允许
    bad_use = [l for l in body.splitlines()
               if "异常" in l and "异常/正常" not in l]
    chk("正文无「异常」作结论用", 0, len(bad_use))

    print()
    print("=" * 84)
    print("⑤ 边界情况")
    print("=" * 84)
    # 不存在的文件
    r = run("facts", str(tmp / "nope.jsonl"))
    chk("文件不存在 → exit=4", 4, r.returncode)
    chk("提示错误", True, "错误" in r.stderr or "不存在" in r.stderr)

    # 空文件
    empty = tmp / "empty.jsonl"
    empty.write_text("", encoding="utf-8")
    r = run("facts", str(empty))
    chk("空文件 → exit=4", 4, r.returncode)

    # 没有 turn 字段的 jsonl
    no_turn = tmp / "no_turn.jsonl"
    no_turn.write_text(
        '{"type":"x","data":{"y":1},"time":1}\n' * 3, encoding="utf-8")
    r = run("facts", str(no_turn))
    chk("无 turn 字段 → exit=5", 5, r.returncode)
    chk("提示格式不受支持", True, "格式" in r.stderr or "turn" in r.stderr)

print()
print("=" * 84)
print("⑥ WorkBuddy 格式支持（2026-12-08 新增）")
print("=" * 84)


def _find_wb_log() -> Path:
    """找一个 WorkBuddy 会话 jsonl 用于测试。找不到就返回不存在的路径（测试会跳过）。

    ⚠️ 原来这里硬编码了「用户主目录 .workbuddy/projects/<项目>/<UUID>.jsonl」。
    改成自动探测最新一个。可用环境变量 ACAS_TEST_WB_LOG 显式指定。
    """
    env = os.environ.get("ACAS_TEST_WB_LOG")
    if env:
        return Path(env)
    root = Path.home() / ".workbuddy" / "projects"
    if not root.is_dir():
        return root / "__none__"
    cands = sorted(root.rglob("*.jsonl"),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    return cands[0] if cands else root / "__none__"


WB = _find_wb_log()
# ⚠️ 下面 3 条是**固定值断言**（5 轮 / 674 事件 / 230 tool），
#    只对 2026-12-08 那次 WorkBuddy 会话成立。
#    自动探测换到别的会话就会报「NO」——看起来像代码坏了，其实是断言绑定了具体数据。
#    所以先核指纹，不匹配就跳过固定值部分，只跑"格式识别"这类与内容无关的断言。
WB_FINGERPRINT = {"turns": 5, "events": 674, "tool": 230}

if not WB.exists():
    print(f"  [跳过] WorkBuddy 日志不在：{WB}")
else:
    r = run("facts", str(WB), "--json")
    chk("WB facts → exit=0", 0, r.returncode)
    if r.returncode == 0:
        d = json.loads(r.stdout)
        ov = d["overview"]
        chk("格式识别为 workbuddy", "workbuddy", ov.get("format"))

        is_wb_baseline = (len(d["turns"]) == WB_FINGERPRINT["turns"]
                          and ov["events"] == WB_FINGERPRINT["events"])
        if not is_wb_baseline:
            print(f"  [跳过固定值断言] 探测到的不是基准 WB 会话")
            print(f"      探测到：{len(d['turns'])} 轮 / {ov['events']} 事件")
            print(f"      基准值：{WB_FINGERPRINT['turns']} 轮 / {WB_FINGERPRINT['events']} 事件")
            print(f"      要跑固定值断言，请设 ACAS_TEST_WB_LOG 指向基准会话")
        else:
            chk("WB 轮次数 = 5", 5, len(d["turns"]))
            chk("WB 事件数 = 674", 674, ov["events"])
            chk("WB tool 总数 = 230", 230, ov["tool_total"])
            # 轮界不能用 role=user（那样会是 7 轮）
            chk("轮界不是 role=user（不是 7）", True, len(d["turns"]) != 7)

    # 强制指定格式
    r = run("facts", str(WB), "--format", "workbuddy")
    chk("--format workbuddy → exit=0", 0, r.returncode)

    # 格式识别不能靠文件名：把 DSH 日志强制当 workbuddy 应该出错或轮数异常
    if REAL.exists():
        r = run("facts", str(REAL), "--json")
        rec_ok = r.returncode == 0
        chk("DSH 日志识别为 dsh", True,
            rec_ok and json.loads(r.stdout)["overview"].get("format") == "dsh")

print()
print("=" * 84)
print("⑦ 无法识别的格式要报错（不能静默给错结论）")
print("=" * 84)
if REAL.exists():
    tmp2 = Path(tempfile.mkdtemp(prefix="diag_bad_"))
    bad = tmp2 / "bad.jsonl"
    # 既没有 data.turn，也没有 timestamp 的连续结构
    bad.write_text(
        '{"foo":1,"bar":"x"}\n{"foo":2,"bar":"y"}\n{"foo":3,"bar":"z"}\n',
        encoding="utf-8")
    r = run("facts", str(bad))
    chk("未知格式 → exit=5", 5, r.returncode)
    chk("提示「无法识别」", True,
        "无法识别" in r.stderr or "格式" in r.stderr)

print()
print("=" * 84)
print("⑧ 重复动作检测（动作级，2026-12-08 新增）")
print("=" * 84)

from diagnose import find_repeats  # noqa: E402


def mk(tool, h):
    return {"tool": tool, "hash": h, "preview": f"{tool}-args"}


# 完全相同的 5 次 → 报 count=5
rep = find_repeats([mk("Bash", "h1")] * 5)
chk("同签名 5 次 → 报 1 条", 1, len(rep["same"]))
chk("同签名 5 次 → count=5", 5, rep["same"][0]["count"] if rep["same"] else 0)

# 恰好 3 次 → 不报（条件是 > 3，不是 >= 3）
rep = find_repeats([mk("Bash", "h1")] * 3)
chk("同签名 3 次 → 不报（条件是 >3）", 0, len(rep["same"]))

# 4 次 → 报（4 > 3）
rep = find_repeats([mk("Bash", "h1")] * 4)
chk("同签名 4 次 → 报", 1, len(rep["same"]))

# 同工具但参数不同 → 不报（签名含参数 hash）
rep = find_repeats([mk("Bash", "h1"), mk("Bash", "h2"),
                    mk("Bash", "h3"), mk("Bash", "h4")])
chk("同工具不同参数 4 次 → 不报", 0, len(rep["same"]))

# 模式重复：AB×3
rep = find_repeats([mk("A", "a"), mk("B", "b")] * 3)
chk("ABABAB → 检出模式重复", True, len(rep["patterns"]) > 0)
if rep["patterns"]:
    p = rep["patterns"][0]
    chk("模式长度 = 2", 2, p["length"])
    chk("重复次数 = 3", 3, p["repeats"])

# 窗口=20：早期 5 次重复被挤出窗口 → 不报
steps = [mk("X", "dup")] * 5 + [mk("Y", f"u{i}") for i in range(20)]
rep = find_repeats(steps)
chk("窗口=20：早期重复被挤出 → 不报", 0, len(rep["same"]))
chk("窗口实际使用 20 步", 20, rep["window_used"])
chk("总步数 25", 25, rep["steps_total"])

# 正常多步（全不重复）→ 不报
rep = find_repeats([mk("A", f"h{i}") for i in range(10)])
chk("全不重复 10 步 → 不报同签名", 0, len(rep["same"]))
chk("全不重复 10 步 → 不报模式", 0, len(rep["patterns"]))

# 集成：真实日志输出里要有 repeat 字段
if REAL.exists():
    r = run("facts", str(REAL), "--json")
    if r.returncode == 0:
        d = json.loads(r.stdout)
        t0 = d["turns"][0]
        chk("turn 有 repeat_same_n 字段", True, "repeat_same_n" in t0)
        chk("turn 有 repeat_pattern_n 字段", True, "repeat_pattern_n" in t0)
        n_rep = sum(1 for t in d["turns"]
                    if t.get("repeat_same_n") or t.get("repeat_pattern_n"))
        chk("真实日志命中 0 轮（实测值）", 0, n_rep)

print()
print("=" * 84)
print(f"  {ok}/{total} 通过")
print("=" * 84)
