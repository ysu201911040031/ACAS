---
name: acas-scope
description: 层数熔断、隔离工作区、外部文字落文件、预算上限、信任分、跳过留档、两振出局。控制「它能动多大范围」。
license: MIT
compatibility: 需要 python3.10+。纯标准库，无第三方依赖。
---

# 范围授权

> **ACAS**（Agent Contract & Audit System）第 3 包 · `acas-scope`
>
> **这个包可插拔：不装它，其余流程照常跑。**
> 每个包末尾都有「本包缺失时」，写明降级路径。

**「范围」不是一句「你别改别的」就能管住的。**

实测教训：派单写「只许改 A」，它改了 `verify_qss.py` 的白名单。
**文字约束 = 无效约束**，必须做成机器能验的闸门。

---

## 什么时候用

- 要限死它只能改几个文件
- 担心它无限套娃（派 agent 去派 agent）
- 担心 token 烧穿
- 它连续犯同类错，要给后果

---

## 本包内容

| 文件 | 内容 |
|---|---|
| `depth-limit.md` | `depth > 8` 不许再派活 |
| `isolated-worktree.md` | 动手前开独立 worktree，别在主仓库改 |
| `ctx-external-text.md` | 编译日志/Issue 不能拼进派单，只引用路径 |
| `budget-limit.md` | turn ≤15 / **token ≤200 万**（按实测改过）|
| `trust-score.md` | 初始 80，接进 guard，不是排行榜 |
| `skip-and-record.md` | 做不了就 skip 留档，不停下等人 |
| `two-strikes.md` | 同类错误两次就丢分支 |

---

## 本包缺失时（降级路径）

**不装本包的后果：范围靠嘴说，基本等于没管。**

最小替代（不用工具也能做）：
1. 派单**最前面**列死允许改的文件（逐条，不写「注意边界」）
2. 收工第一件事：`git diff --name-only` 逐条比对
3. 超出一个文件 → 判定不合格，要求回退
4. 连续两次越界 → 换会话重来（两振出局）

**代价**：没有预算硬闸门（token 可能烧穿）、没有信任分累计后果。

---

## 与其它包的关系

| 包 | 关系 |
|---|---|
| `acas-core` | 依赖：闸门接在 core 的 `dispatch-note` |
| `acas-proof` | 配合：越界判定要用 proof 的回收单 |

> **依赖方向是单向的**：其余包可依赖 `acas-core`，`acas-core` **不依赖任何包**。
> 这样 core 永远能独立工作，拆掉任何一个上层包都不影响它。
