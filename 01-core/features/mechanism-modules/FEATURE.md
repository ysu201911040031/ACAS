# 模块划分续（模块化单体）

> **所属**：acas-core · 契约内核
> **总管**：见 `../../SKILL.md`
> **新增**：2026-12-25（用户要求「继续模块划分思路」）

---

## 一句话

**六包保留作文档路由，运行时是一个模块化单体：`orchestrate.py` 5,819 行按「共享写入口」实测归成 11 个模块，
其中 `store` 是唯一叶子（入度 73 / 出度 0）。下一步不是拆包，是把 22 个绕过统一事务入口的写路径收口。**

---

## 起点：圆桌已经定下的（不重复论证）

2026-12-14 圆桌（`discussion/2026-12-14-frontier-models/60-新议题/RESOLUTION-演进方向.md`）三方共识：

| # | 共识 |
|---|---|
| 1 | 六包保留作**人的阅读路由**，不推倒重数 |
| 2 | 运行时用**模块化单体**，不新增 registry / scheduler / arbiter 三个包 |
| 3 | 三个真实边界：**契约与授权 / 工作项与执行 / 提交与裁决** |
| 4 | 代码落点：`01-core/scripts/ledger.py`（事务与幂等）、`01-core/scripts/execution.py`（授权与裁决，**未建**） |

**本轮（2026-12-25）的增量**：把「模块化单体」从一句话变成**可复核的数**——
逐函数归到模块、统计行数与跨模块调用入度/出度、审计写入口。

---

## 实测：5,819 行 → 11 个模块（A 级，AST 统计）

命令：`python - <脚本>` 用 `ast.parse` 把 `orchestrate.py` 的顶层函数/类按归属表归类（脚本在本轮 `_scratch`，逻辑见文末「怎么验」）。

| 模块 | 函数 | 行数 | 入度 | 出度 | 管什么 |
|---|---:|---:|---:|---:|---|
| **store** | 6 | 346 | **73**（函数调用）/ 77（含 `_state_lock()` 类实例化 4 次） | **0** | `jload` / `jsave` / `_jsave_locked` / `_merge3` / `_ver_of` / `_state_lock` |
| execution | 12 | 316 | 6 | 24 | attempt 四子命令 + `_resolve_attempt` + `derive_owner` / `cmd_owner` |
| evidence | 8 | 693 | 0 | 46 | `claim` / `receipt` / `claims` / `receipts` / `run_cmd_and_capture` |
| contract | 9 | 872 | 0 | 92 | `contract-*` 六命令 + `propose` / `adopt` |
| workdir | 23 | 822 | 23 | 19 | `work-init` / `work-check` / 目录模板 / 绑定保护 |
| dispatch | 1 | 311 | 0 | 13 | `cmd_dispatch_note` |
| limits_scope | 16 | 794 | 6 | 58 | `skip*` / `budget` / `depth` / `workspace*` / `mode` / `context` / `should-split` |
| checkpoint | 5 | 208 | 0 | 14 | `checkpoint(s)` / `rollback` / `layers` |
| trust | 12 | 241 | 7 | 12 | 信任分 + `review-paths` + `strictness` + `_tick` |
| ops | 10 | 196 | **165** | 2 | `now` / `die` / `_node` / `backup` / `clean` / `reset` / `doctor` / `probe_port` |
| cli | 1 | 378 | 0 | 0 | `main()` 47 个子命令的 argparse |

**合计 103 个顶层定义，覆盖 5,177 / 5,819 行**（差 642 行 = 模块级常量、注释块、import）。

### 这张表说明什么（三条）

1. **`store` 入度 73、出度 0** —— 唯一叶子。所有 9 个模块都调它，它不调任何人。
   圆桌那句「它单独成模块的理由不是职责清晰，是唯一写入口」**被数字证实**。
2. **`ops` 入度 165** —— `now()` / `die()` / `_node()` 是全局工具，不是业务模块；
   把它并进任何业务模块都会制造假依赖。
3. **`contract` 出度 92、`limits_scope` 出度 58** —— 这两个是「最会调别人」的模块，
   拆分时它们最先受影响；`evidence` 出度 46 但入度 0（没人调它，它调别人）。

---

## 第二个实测：写入口没收口（这是下一步该做的）

**`store` 的入度是 73，但只有 4 个命令是「整段持锁」的。**

| 写入口 | 调用点数 | 说明 |
|---|---:|---|
| `jload(` | 41 | 读 |
| `jsave(` | **26**（分布在 **22** 个函数） | 写（自带锁，但只锁「写」这一步） |
| `_jsave_locked(` | 7 | 调用方必须已持锁 |
| `_state_lock(` | **4** | 只有 `attempt-start` / `attempt-renew` / `work-init` / `receipt` 整段持锁 |

**含义**：22 个函数是「`jload` → 判断 → `jsave`」裸奔——
`jsave` 内部的锁只保护写，保护不了「读-判断-写」整段。
这正是 2026-12-15 研究员复核时说的「只锁最后一次保存无效」。

**另外三个实测（都是「看起来做了、实际没接上」）**：

| 发现 | 证据（A 级） | 为什么危险 |
|---|---|---|
| `ledger.py` 是**孤岛** | 全仓 `grep -E "^\s*(import ledger\|from ledger)"` **0 处命中**；`orchestrate.py` 里只有一句注释提到它 | 「实现了事务层」≠「用上了」 |
| `cmd_should_split_old` 是**死代码** | 定义了 48 个 `cmd_*`，`main()` 只注册 47 个 | 改它不会生效 |
| `ledger` 与 `orchestrate` 各有一套锁参数 | `ledger.py` 超时 15s / 清理阈值 `max(timeout*4,60)`；`orchestrate` 超时 20s / 阈值 120s | 同一把 `.lock` 文件，两套规则 |

---

## 迁移顺序（按「能不能过测试」排，不按「修什么」排）

| 步 | 做什么 | 判据（可复核） | 状态 |
|---|---|---|---|
| **M0** | 四条准入门槛可重跑：`test_ledger_gates.py` | 9/9 通过 + 投毒后门槛 2 变红 | ✅ **2026-12-25 已做** |
| **M1** | 22 个直接 `jsave` 的写路径收进 `store` 的统一事务入口（不改行为，只换入口） | `test_ledger_gates.py` 9/9 + 20 并发不丢 | ❌ 未做 |
| **M2** | 抽 `execution.py`（attempt + owner 纯函数） | 依赖 store；不依赖 evidence/contract | ❌ 未做 |
| **M3** | `claim` 契约闸门（draft 下 exit 6 + `--no-contract-gate` 留痕） | 评估已写：`ref-gotchas/CLAIM-GATE-评估.md` | ❌ 未做 |
| **M4** | `stale` 语义对齐（先入账后换代 / 租约过期未换代） | 研究员复核 §3 的两个未覆盖顺序 | ❌ 未做 |
| **M5** | 残留锁清理：只在确认持有者已死时才清 | 死进程残留锁可清；活锁不被误删 | ❌ 未做 |

**明确不做**（圆桌共识，写在这里防下一轮重新讨论）：

- 不新建包（六包是阅读路由，不是运行单元）
- 不建调度中心（「只有出现真争用时才做」）
- 不做跨机分布式锁（单机文件锁，不假装能跨机）
- 不把 32 篇 FEATURE 翻译成 32 个插件

---

## 反例 / 踩坑（都真发生过）

### 坑 1：把「职责分开」当成「分成包」

2026-12-15 主持人原方案是 6 包 → 8 包（registry / scheduler / arbiter）。
研究员与乙同时反对：「职责分开是设计原则，分成包是物理部署」。
**教训**：模块边界先在**同一份账本**里记清楚，结构分裂是最后一步。

### 坑 2：实现了事务层，却一处都没接

`ledger.py`（327 行，自测 5/5）自 2026-12-15 进仓库后**从未被 import**。
「汇报说 ledger 事务层完成」与「`orchestrate.py` 的 22 个写路径还在裸奔」**同时为真**。
**教训**：判「做完了」要问「谁在调它」——`grep -c "import ledger"` 是 0 就是 0。

### 坑 3：以为「加了锁」就是「安全了」

`jsave` 有 `O_CREAT|O_EXCL` 锁，但只护写；`attempt-start` 第一版也只调 `jsave`，
实测**三个进程同时拿到执行权**。整段持锁之后才真的互斥。
**教训**：锁要护「读-判断-写」整段，不是只护写。

---

## 正例：应该这样写

```python
# ✓ 对：写路径统一走 store 的事务入口，而不是各自 jload→jsave
with transaction(STATE) as tx:
    n = tx.data["nodes"][node]
    if _active_attempt(n):          # 判断在锁内
        raise LedgerConflict("已有生效的执行权")
    n["attempts"].append(rec)       # 改在锁内
# 退出 with 时提交；异常不落盘

# ✗ 错：先 jload，锁外判断，再 jsave（当前 22 个函数的写法）
d = jload(STATE, {"nodes": {}})
if _active_attempt(d["nodes"][node]):
    return die(5, "...")
jsave(STATE, d)
```

---

## 怎么验

```bash
# 1) 四条门槛可重跑（2026-12-25 实测 9/9）
python test_ledger_gates.py

# 2) 模块表可复算：用 AST 数顶层定义归属（本轮脚本见 discussion 记录）
#    关键三个数：store 入度 73 / 出度 0；jsave 调用点 26；_state_lock 调用点 4

# 3) 写入口是否收口（M1 的验收）
grep -c "jsave(" 01-core/scripts/orchestrate.py     # 目标：22 个函数 → 0 个直接调

# 4) 五项检查
python check_structure.py && python check_pluggable.py && \
python check_refs.py && python check_quality.py && python test_check_refs.py
```

---

## 边界 / 代价

- **这张模块表是「归属表」不是「代码已拆」** —— 所有函数还在同一个文件里；
  表只说明「如果要拆，边界在哪」。**不许写成「已模块化」。**
- **行数按函数体算**，不含模块级常量与注释；覆盖率 5,177/5,819 = 89%。
- **`_state_lock` 的 4 个调用点可能漏** —— 若有命令通过别的函数间接持锁（如 `_apply`），
  本表会把它算成裸奔。这是静态统计的局限。
- **M1 是行为不变的重构**，风险在「改入口时把异常路径改错」；每改一个都要跑门槛测试。
- **`ledger.py` 与 `orchestrate.py` 两套锁参数**（15s/60s vs 20s/120s）——
  M1 收口时顺手统一，**别现在改**（没测过）。

---

## 证据分级

| 结论 | 等级 | 依据 |
|---|---|---|
| 11 个模块、103 个顶层定义、5,177/5,819 行 | **A** | 本轮 AST 实测 |
| store 入度 73 / 出度 0 | **A** | 同上（跨模块调用计数） |
| jsave 26 处 / 22 函数；_state_lock 4 处 | **A** | 同上 |
| `ledger.py` 全仓 0 处 import | **A** | `grep -E "^\s*(import\|from) ledger"` 0 命中 |
| `cmd_should_split_old` 未注册 | **A** | 48 个 `cmd_*` vs `--help` 47 个子命令 |
| 两套锁参数不一致 | **A** | 读 `ledger.py` 与 `orchestrate.py` 源码 |
| 三个真实边界「应该这样分」 | **C** | 圆桌决议（乙的表述），本轮未推翻也未新验 |

---

## 下一步（已写进持续任务）

1. 先做 M1（写入口收口），因为它让 M2–M5 全部变便宜。
2. 每次只做一步，做完跑 `test_ledger_gates.py` + 五项检查。
3. 不做的事写在上面「明确不做」——下一轮不要重新讨论。
