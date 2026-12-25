# ACAS v3.0.0 · 稳定版说明

> **打 tag 时间**：2026-12-25
> **基线**：`main` @ `3d183f2`（tag 指向此提交）
> **口径**：本文件里每个数字都是 2026-12-25 本轮实测，不是转录。

---

## 一、这一版是什么

ACAS v3 的第一个**可复现的稳定基线**：六项检查全部 exit 0，四条准入门槛有可重跑测试。

| 项 | 结果 |
|---|---|
| 结构 | `check_structure.py` exit 0：包 6 / 总管 6 / 功能 **34** / FAIL 0 / WARN 0 |
| 质量 | `check_quality.py` exit 0：34 个功能，最高 100 / 最低 100 / 平均 **100.0** / 低于 60 的 0 个 |
| 可插拔 | `check_pluggable.py` exit 0（6 条 SKILL.md >100 行的 WARN，不阻塞） |
| 引用 | `check_refs.py` exit 0：254 处检查 / 0 问题 |
| 引用自测 | `test_check_refs.py` 4/4 通过 |
| **四条准入门槛** | **`test_ledger_gates.py` 9/9 通过**（本轮新增，此前仓库里没有） |

## 二、这一版包含什么

### 功能（6 包 × 34 功能）

| 包 | 功能数 | 本轮变化 |
|---|---:|---|
| `01-core` 契约内核 | 12 | **+ `mechanism-modules`**（模块划分续） |
| `02-proof` 举证验收 | 5 | — |
| `03-scope` 范围授权 | 7 | — |
| `04-dispatch` 派单生成 | 2 | — |
| `05-metrics` 度量与自优化 | 4 | **+ `metric-self-improve`**（Agent 自我完善总结） |
| `06-research` 调研结论 | 4 | — |

### 运行时

- `01-core/scripts/orchestrate.py`：5,819 行 / **47 个子命令**（`--help` 实测）
- `01-core/scripts/ledger.py`：327 行（事务层；**注意：尚未被 `orchestrate.py` 导入**，见「已知限制」）
- `test_ledger_gates.py`：356 行（本轮新增，四条准入门槛可重跑）

### 关键实测（本轮，A 级）

- **四条准入门槛**（乙的定义）：9 条断言全过；**投毒验证**（把争领互斥 `if cur:` 改成
  `if False and cur:`）→ 只有门槛 2 变红，其余 8 条仍绿 → 测试真的在断言。
  测试全程在临时副本跑，**真 `state.json` 的 md5 前后一致**（`f3629789…`）。
- **模块表**：AST 把 5,819 行归成 **11 个模块**（103 个顶层定义，覆盖 5,177 行 / 89%）；
  `store` 入度 73 / 出度 0（唯一叶子）；`jsave(` 26 处分布在 22 个函数；
  `_state_lock(` 仅 4 处（attempt-start / attempt-renew / work-init / receipt）。
- **`ledger.py` 是孤岛**：全仓 `grep -E "^\s*(import|from) ledger"` **0 处命中**。

## 三、已知限制（不隐瞒，写在这里）

| # | 限制 | 证据 |
|---:|---|---|
| 1 | **`ledger.py` 未被 `orchestrate.py` import** —— 事务层写了但没接 | 全仓 0 处 import |
| 2 | **22 个函数直接 `jsave`（只锁写，不护「读-判断-写」整段）** | AST 统计 |
| 3 | `claim` 契约闸门（draft 下改 exit 6）**只评估未实施** | `ref-gotchas/CLAIM-GATE-评估.md` |
| 4 | `stale` 语义只覆盖「先到后换代」，另两种顺序未覆盖 | 研究员 2026-12-15 复核 §3 |
| 5 | 残留锁只在年龄超阈值时清，未确认持有者已死 | `ledger.py` `file_lock` |
| 6 | `metric-self-improve` **只有模板没有自动闸门** | 该 FEATURE 已如实写明 |
| 7 | 6 个 SKILL.md 均 >100 行（WARN，不阻塞） | `check_pluggable.py` |
| 8 | 跨机分布式锁**不做**（单机文件锁） | 圆桌共识 |

**对外应该这样说**：ACAS v3.0.0 能安全支撑**单机多进程**的契约 / 举证 / 验收闭环
（四条门槛可重跑验证）；**跨机、跨 agent 系统接入、组合验收还没有做**。

## 四、下一版（v3.1）的待做顺序

按 `01-core/features/mechanism-modules/FEATURE.md` 的「迁移顺序」：

| 步 | 做什么 | 判据 |
|---|---|---|
| **M1** | 22 个 `jsave` 写路径收进 `store` 统一事务入口 | 门槛测试 9/9 + 20 并发不丢 |
| M2 | 抽 `execution.py`（attempt + owner 纯函数） | 只依赖 store |
| M3 | `claim` 契约闸门实施 | 评估文档的验收口径 |
| M4 | `stale` 语义对齐 | 研究员复核的未覆盖顺序 |
| M5 | 残留锁清理（确认持有者已死才清） | 死锁可清、活锁不误删 |

**明确不做**：不新建包 / 不建调度中心 / 不做跨机锁 / 不把 34 篇 FEATURE 翻译成插件。

## 五、与 DSH 三个对话的模型变动（2026-12-25 提醒，记录在案）

用户 2026-12-25 提醒：**「和 dsh 的三个对话模型都发生了变动」**。
实测 DSH 会话日志（`~/.dsh/sessions/--H-agent-ACAS--/`）的 `model/selection` 事件，
2026-12-25 14:30–14:31 确有 4 个会话切了模型（provider 从 `modelfold` 切到 `modelfold-backup`）：

| 会话 | 之前 | 现在（pending → 下轮生效） |
|---|---|---|
| `446fd011` lane-77003ce8 资料研究员 | `modelfold` / gpt-6.2-astra | `modelfold-backup` / **gpt-6.3-astra**（medium） |
| `292fde74` Talk to Others and Wait | `modelfold` / gpt-6.3-astra（high） | `modelfold-backup` / **gpt-6.3-astra**（medium） |
| `35779661` Brief pause to talk elsewhere | `modelfold-gemini` / gemini-4-hydrogen | `modelfold-backup` / **gemini-4-neon**（high） |
| `b96c3203` 资料查找任务 | `modelfold` / gpt-6.2-astra | `modelfold-backup` / **gpt-6.2-sol**（medium） |

**继续对话时注意**：
1. 这三个对话的**模型身份已变**——历史结论是在旧模型下产出的，新模型不继承旧模型的能力假设（尤其 `gpt-6.3-astra`/`gemini-4-neon` 都是首次在该会话上跑）。
2. **上下文仍在**（`292fde74` 157k/400k、`35779661` 176k/1M），换模型不清上下文——但要重新确认：
   新模型是否接受旧 context 格式（`gpt-6.2-astra` → `gpt-6.3-astra` 同族，风险较低）。
3. 与它们对话时，**先让它们复述上一轮结论再继续** —— 换了模型后「记得」和「理解」不是同一件事。
4. 本轮未向 DSH 派单（见下节）。

## 六、本轮没做什么

- 未向 DSH 三个会话派单（用户要求「整理好，完成稳定版本后可继续与图中 agent 对话」——稳定版本完成前不对话）
- 未 push tag 到 origin（tag 仅本地；push 需另行确认）
- 未做 M1–M5 任何一项（留给每天 09:00 的持续任务）
- 未处理仓库里 54 个含本机用户名路径的历史文件（早于本轮，全部已在 origin/main 上）

---

**署名**：deepseek4.1Flash_4932
