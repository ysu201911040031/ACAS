# attempt（执行尝试）设计

> 2026-12-15 03:20
> 乙的四条准入门槛里，第 2、3 条都依赖这个概念：
> 2. 争领只有一个授权 → 需要"谁持有哪一次尝试"
> 3. 过期代次不能覆盖 → 需要"代次递增"

---

## 一、为什么需要

### 现状的问题

```json
"claims": [
  {"at": "t", "text": "...", "node": "qss", ...}
]
```

**一条 claim 只记录"谁在什么时候说了什么"，不记录：**

- 这是第几次尝试？（重试、换人、接替都无标识）
- 谁持有的？（只能从 `cwd` 猜）
- 什么时候过期？（无限期有效）

### 乙的表述

> **换人不产生第二份需求；分工也不是互相重试。**
>
> 同一撰写工作项的第二次尝试 = 新的 attempt，属于同一个 work item。

---

## 二、最小设计（不加新文件，只加字段）

### 2.1 节点级：attempts 台账

```json
"attempts": [
  {
    "attempt_id": "att-3",
    "gen": 3,                        // 代次，单调递增
    "by": "agent-A",                 // 谁持有
    "started_at": "2026-12-15 03:00",
    "lease_until": "2026-12-15 04:00",   // 租约到期
    "status": "active",              // active / expired / submitted / abandoned
    "workdir": "H:/.../work/qss",    // 这次尝试的工作区（下沉到 attempt）
    "baseline": "sha256:..."          // 起始基线（可选）
  }
]
```

### 2.2 claim / receipt 加两个字段

```json
"claims": [
  {"at": "t", "text": "...", "attempt_id": "att-3", "gen": 3, ...}
]
```

**向后兼容**：老数据没有这两个字段 → 视为 `attempt_id: null, gen: 0`（"史前"）。

### 2.3 判定规则

| 场景 | 判据 | 结果 |
|---|---|---|
| 争领 | `attempts` 里有 `status=active` 且 `lease_until` 未过 | **拒绝，返回当前持有者** |
| 续租 | 同 `attempt_id` | 更新 `lease_until` |
| 过期 | `lease_until` 已过 | `status=expired`，可被新 attempt 接替 |
| 迟到提交 | `gen` < 当前最大 `gen` | **接受但归档，不改变当前候选** |
| 正常提交 | `gen` == 当前最大 | 正常接受 |

---

## 三、不做什么（诚实划界）

| 不做 | 为什么 |
|---|---|
| 不做分布式锁 | 单机文件锁够用，不假装能跨机 |
| 不做自动合并提交 | 两个 agent 改同一文件无法自动合并，只能拒绝 + 人工 |
| 不做跨 agent 身份认证 | 那是"接入外部 agent"的议题，本轮只做**本地 attempt** |
| 不改 claim 的验证逻辑 | 跑命令 + 匹配 `--expect` 与 attempt 无关 |

---

## 四、实现顺序

1. **`attempt` 子命令**：`attempt-start` / `attempt-renew` / `attempt-list` / `attempt-end`
2. **`claim` 接受 `--attempt` 参数**，写进 `attempt_id`/`gen`
3. **`receipt` 接受 `--attempt` 参数**，同上
4. **校验**：提交时 `gen` 小于当前 → 归档不覆盖

**不改 43 个调用点**：新参数可选，老用法继续工作。

---

## 五、验证方式（对应乙的四条门槛）

| # | 测什么 | 怎么测 |
|---|---|---|
| 2 | 争领只有一个授权 | 两个进程同时 `attempt-start`，只有一个成功 |
| 3 | 过期代次不能覆盖 | att-1 过期 → att-2 生效 → att-1 提交被拒 |
| 4 | 回单重放只结算一次 | 同 `receipt_id` 三次提交 → 一份回执 |

（第 1 条已由 ledger 的三方合并解决：20 并发 20/20）
