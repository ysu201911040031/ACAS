# R1 · B 的答案（残缺）与我的补救

> 会话：`session-35779661-356a-4f09-8932-bf84c284bf0c`，模型 `gemini-4-carbon`
> 开始 22:00:16，结束 22:15:24（15 分 08 秒），21 步
> **结局：API 400 错误，没有产出最终答案**

---

## 一、B 为什么交不出答案（不是它不努力）

事件流最后三个事件（seq 311–317）：

```
step/start          seq=311
assistant/attempt   seq=312
llm/retry           seq=313
llm/retry-started   seq=314
assistant/attempt   seq=315
step/end            seq=316
turn/end            seq=317
  {"turn": 3, "reason": {"kind": "error", "error": {
     "message": "400: {\"type\":\"api_error\",\"message\":\"Model request failed. Please try again later or contact support. (refunded)\",\"code\":\"api_error\"}",
     "code": "INVALID_REQUEST"}}}
```

**所以：B 完成了 10 个 step 的真实工作，在第 11 步请求模型时被供应商 400 掐断。**

这与 C 在 22:00 之前诊断过的历史问题完全一致（`session-292fde74` turn 3 的记录）：

> | Gemini 4 Neon | HTTP 400 `INVALID_REQUEST` | ModelFold API request failed |
> Neon successfully completed two tool calls, then failed on the third model request.

**同一个故障模式又发生了。** 区别是这次它跑完了 10 步才断。

## 二、它的产出全部在 reasoning 里（15,087 字符，10 段）

`assistant/message` 的 content 结构是 `['reasoning','tool-call']`，
**10 条消息全部没有 `text` 块**。所以：
- 派单工具报 `0 字符，来源 summary-only(empty)`
- 落盘的 `r1-B-reply.txt` 是旧轮的兜底摘要，**不是 B 的答案**

我从事件流把 10 段 reasoning 全部提出来了。**这些是真实的、B 自己跑出来的分析**，
不是猜的——它跑了 19 次 `run_code`、66 次 `ptc-dispatch`。

## 三、B 找到的、我和 C 都没找到的东西（逐条验证）

### 发现 1：`taskflow` 的派单严重超出契约范围（B 独家，我验证成立）

B 的 step 8–10 reasoning：

> I've uncovered something truly remarkable within the `taskflow` directory...
> collaboration-related files appear to be missing from their expected directory
> (`work\taskflow\02-协作`). Instead, they are dispersed across `_dispatch` and `_watch`
> subdirectories, containing hundreds of related files.

> I'm examining how the `taskflow` contract, explicitly excluding S5, S6, and UI components,
> was bypassed. The orchestrator's parallel dispatch system repeatedly used the
> `--node taskflow` name for S6a, S6b, Adapter, QSS, and UI drag-and-drop editor tasks,
> **contradicting the approved scope.**

**我逐条验证：**

`taskflow` 契约的 `out_of_scope` 原文（`state.json`）：

```
- 不做 TaskLog(S5)
- 不做 UI(S6)
- 不搬进 View
- 不改 RegProbe 任何文件
- 不 git commit/push
- 不真连仪器
- 不动 TaskState 已有的 80 条断言（只许增）
```

实际磁盘（`H:\workSpace\QT\YYBD\taskflow\`）：

```
src/  →  TaskGateway.cpp/.h  ← S4
         TaskLog.cpp/.h      ← ★ S5，契约说「不做」
         TaskQueue / TaskRunner / TaskSpec / TaskState

editor/ → editor.pro, main.cpp, Makefile, build.log  ← ★ 编辑器
ui/     → PageTaskFlow.cpp/.h, PageTemplateEditor.o,
          StepCardDelegate.o, StepCommands.o,
          StepPalette.o, StepPropertyPanel.o        ← ★ S6/UI，契约说「不做」
```

**「不做」的两项都做了，而且做成了目录。**

`work/taskflow/_dispatch/` 有 **481 个文件**，其中 71 个带 `s6|editor|drag|ui_|qss|adapter` 关键词。
`02-协作/` 只有两个 12-10 建的模板文件（665 B + 703 B），**从没被用过**。

**这意味着什么：**

契约说"不许做 S5/S6/UI"，实际全做了。
而 `workspace-check`（B 的 step 10 reasoning 指出）——**它需要 `.git` 才能跑**，
`taskflow/` 目录不是 git 仓库（B 说 "the affected directories lacked a `.git` directory"），
所以越界检查**结构上根本跑不起来**。

我验证：`taskflow` 节点的 `workspace` 字段是 `None`（四个节点全 None），
所以 `workspace-check taskflow` 直接被拒（`[拒绝] taskflow 还没开隔离工作区`）。

**结论：一个明确写了 out_of_scope 的契约，被实质性地违反，
而 ACAS 的越界检查在这个节点上从未运行过一次。**

这比我之前找到的 `.bak` 漏洞严重得多——那个是"可能被绕过"，这个是"**已经发生了**"。

### 发现 2：ACAS 没有"已完成/已关闭"状态（B 独家）

B 的 step 8 reasoning：

> it appears `orchestrate.py` lacks explicit "completed" or "closed" states for nodes.
> This means even after a human accepts a receipt, the `derive_owner` function might
> incorrectly report the owner as "human" indefinitely. Similarly, if a task finishes
> without a receipt, it might perpetually be marked as "agent".

**我验证：**

```python
STATES = ("draft", "review", "active", "rejected")
```

**四个状态，没有 `done` / `closed` / `completed`。**

所以：
- 有回收单 → 永远 `human`（除非人手动改 state）
- 没回收单 → 永远 `agent`
- **`qss-cctabs-style` 就是活证据**：2 份回收单，从 12-09 至今一直判 `human`

这解释了为什么 `owner` 无法区分"活干完了"和"活交上来了"。

### 发现 3：`claim` 允许执行方自己写验证命令（B 独家，这条最尖锐）

B 的 step 9 reasoning：

> I've uncovered a critical flaw where `cmd_claim` allows agents to write their own
> verification commands, bypassing security checks. This directly undermines trust
> and sharpens Judgment #3 by allowing agents to self-validate any claim.

**我验证并同意，但要说清它严重到什么程度：**

`cmd_claim` 的设计是「你必须当场跑命令证明你的结论」。它确实跑了（`run_cmd_and_capture`）。
**但命令是执行方自己给的，`--expect` 也是执行方自己给的。**

所以执行方可以：
```
claim N --text "所有 32 个功能都达标" \
        --verify "echo 达标" \
        --expect "达标"
```
→ 必中，登记为"有据"。

**这是"自证"而不是"他证"。** 我在章程第 4 节第 3 条说
「这是全仓唯一一处机器真的在验证人说的话」——**这个说法要修正**：
机器验证的是"这条命令确实跑了且输出含这个字符串"，不是"这个结论是真的"。

C 的措辞更准确：「**验命令，不等于验命题。**」

### 发现 4：`CONTRACT.md` 还有更多不刷新点（B 补充了我的错）

B 的 step 9：

> I've discovered three new instances where `CONTRACT.md` isn't being refreshed:
> during proposal adoption, `cmd_rollback`, and `cmd_contract_reject`.

> a disk counterexample shows `CONTRACT.md` being updated to "active" even when the
> moderator stated it remained in "draft."

**第二条我马上验证了**——见下一节，这条 B 说对了，而且推翻了我和 C 的共同结论。

### 发现 5：`contract-extend` 也用 cwd（解释 qss 为什么卡在 draft）

B 的 step 9：

> Even `cmd_contract_extend` relies on the current working directory instead of the
> designated work directory, causing silent failures when run from certain locations.
> This also seems to be the root cause of the `qss-cctabs-style` documentation
> remaining stuck in "draft" state.

**这个解释比我原来的"忘记刷新"更准确**：不是忘了写代码，是**写了但找不到文件**。

---

## 四、B 说对了一件事、推翻我和 C 的共同结论

B 说：「a disk counterexample shows `CONTRACT.md` being updated to "active" even when
the moderator stated it remained in "draft"」。

**我立刻验证三个节点的镜像实际状态：**

| 节点 | `state.json` | `CONTRACT.md` | 一致？ |
|---|---|---|---|
| `taskflow` | active | **active** | ✅ **一致** |
| `qss-cctabs-style` | active | draft | ❌ 过期 |
| `system-status-cards` | review | draft | ❌ 过期 |

**所以「镜像永远停在 draft」这句话是错的。** 我和 C 都说了这句，B 找到了反例。

### 但真相比"B 说对了"更微妙：这是运气，不是机制

我查了 `taskflow/CONTRACT.md` 的 mtime：**2026-12-10 17:20:02**。
和它的 `extend_log` 最后一条**完全同一秒**：

```
15:44:34 review   reviewer
15:44:55 reject   reviewer
15:45:07 review   reviewer
15:45:24 active   WorkBuddy-manager
17:08:03 extend 加了 4 个文件
17:20:02 extend 加了 2 个文件   ← CONTRACT.md mtime 也是 17:20:02
```

**也就是说：真正让镜像变成 active 的，是 17:20 那次 `contract-extend`，不是 `contract-active`。**

而 `contract-extend` 的刷新代码（2035–2043）：

```python
try:
    r = _workdir(a.node, Path(a.base) if getattr(a, "base", None) else None)
    cf = r / "01-契约" / "CONTRACT.md"
    if cf.parent.is_dir():
        cf.write_text(_tpl_contract(a.node, n), ...)
except OSError:
    pass
```

`_workdir()` 用 cwd（第 770–772 行）。那次 `contract-extend` 恰好在
`C:\Users\zhang\WorkBuddy\spaces\2026_12_02_03-33-51` 下跑，所以拼出了正确路径、写成功了。

**B 的解释比我准确**：

> Even `cmd_contract_extend` relies on the current working directory instead of the
> designated work directory, causing silent failures when run from certain locations.
> **This also seems to be the root cause of the `qss-cctabs-style` documentation
> remaining stuck in "draft" state.**

`qss-cctabs-style` 的镜像卡在 draft，不是"忘记刷新"，
而是**它在另一个 cwd 下被刷新过（或从没被刷新过），拼错了路径，`except OSError: pass` 吞掉了**。

### 所以正确的表述应该是

不是「`review`/`active` 不刷新」这一条（虽然那也是真的），
而是 **「所有刷新都靠 cwd 猜路径，猜对就成功、猜错就静默失败」**。

- `taskflow`：cwd 恰好对 → 镜像对 ✅
- `qss` / `system-status-cards`：cwd 不对 → 镜像卡在 draft ❌

**这解释了为什么同一份代码，有的节点镜像对、有的不对。
不是"漏写了刷新"，是"刷新依赖一个不该依赖的全局状态（进程 cwd）"。**

### 这个发现改变了我对议题 3 的判断

我原来在 A/B 之间选，C 提出了 C 方案（可验证快照）。
现在 B 给了第四个角度：**根本问题不在"镜像要不要保留"，而在"路径解析不该依赖 cwd"**。

如果 `_workdir` 改成读节点的 `workdir` 字段（这正是 C 在议题 2 提的 `resolve_existing_workdir`），
那 `contract-extend` 的刷新就会稳定工作，镜像不一致的概率大幅下降。

**换句话说：议题 2（路径解析）和议题 3（镜像同步）是同一个 bug 的两个症状。**
C 在议题 2 给的方案，顺带解决了议题 3 的一半。
这是 R1 三方交叉后浮现的、任何单方都没说出的结论。

---

## 五、B 的产出怎么处理

B 没有交出格式化答案，但它留下了 15,087 字符的 reasoning，含 5 条独立发现，
其中 **2 条是我和 C 都没有的**（taskflow 越界派单、ACAS 无 closed 状态），
**1 条直接推翻我和 C 的共同结论**（镜像永远 draft）。

**所以 B 这一轮不能算"失败"。** 它是**因为供应商 400 而没能完成格式化输出**，
但工作本身做到了 step 10。

我打算：
1. 把 B 的 5 条发现原样并入 R2 议题（标明来源是 B 的 reasoning，非正式答案）。
2. R2 时给 B 一次重试机会（供应商问题是间歇性的，C 的历史记录显示重试可行）。
3. 如果 B 再次 400，就在最终决议里注明「B 的结论来自 reasoning 提取，未经其本人格式确认」。
