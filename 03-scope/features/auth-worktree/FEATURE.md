# 隔离工作区

> **所属**：acas-scope · 范围授权
> **总管**：见 `../../SKILL.md`

# 动手前开独立 worktree，别在主仓库改

> 从 SKILL.md 拆出（按主题，一条机制一篇）。**怎么做**看这里，**什么时候用**看 SKILL.md。

### 6 动手前开**独立 worktree**，别在主仓库改

```bash
python scripts/orchestrate.py workspace <节点> --repo <主仓库> --allow-dirty
```

**为什么必须隔离**（2026-12-06 实测教训）：

执行方直接在主仓库改 → `git status` 里既有「它改的」也有「别人改的」
→ 验收时 `git diff` **分不清谁改了什么** → **整个越界检查失效**。

主流方案（Composio Agent Orchestrator / Orca / ZeroLabs）都用同一招：
每个 agent 一个独立 worktree + 独立分支。

**实测代价**：建 4.1 秒 / 占 28 MB（共享 `.git` 对象库，不复制）。

改完过闸：

```bash
python scripts/orchestrate.py workspace-check <节点>
# 契约外的改动 → exit=8，直接判不合格
# 第二次越界 → 提示 Strike 2，整个工作区丢掉
```

丢弃整个工作区（**改动全部消失，这是「可回退」的终极形式**）：

```bash
python scripts/orchestrate.py workspace-drop <节点> --force
```

---

## 怎么验：三条命令能否真的分出"谁改的"

```bash
# ① 开隔离区（4.1 秒 / 28MB）
orchestrate.py workspace N --repo <主仓库> --allow-dirty

# ② 改完过闸 —— 契约外的改动必须 exit=8
orchestrate.py workspace-check N

# ③ 越界两次 → 提示 Strike 2，整个工作区丢掉
orchestrate.py workspace-drop N --force
```

**关键判据**：② 必须真能分出「契约内 / 契约外」。
**验法**：故意改一个契约外的文件，跑 `workspace-check`，期望 `exit=8`。

**证据等级**：
- **A（实测）**：`workspace` / `workspace-check` / `workspace-drop`
  三个命令都存在，参数从 `--help` 原文抄的
- **B（强推断）**：`4.1 秒 / 28 MB` 来自本文件原有的实测记录，
  **本轮没有重测**（重测要真的建一个 worktree）

---

## 反例：不隔离会怎样

### 反例 1 · 主仓库里改，`git diff` 分不清谁改的（2026-12-06 实测）

执行方**直接在主仓库改**：

```
git status 里既有「它改的」也有「别人改的」
  → 验收时 `git diff` 分不清谁改了什么
  → 整个越界检查失效
```

> **这条最要命的地方**：不是"改错了"，是**"改对也认不出来"**。
> 越界检查的前提是"能把两次改动分开"，隔离工作区就是为了这个前提。

**证据等级**：**A（实测）** —— 2026-12-06 实际遇到并记录。

### 反例 2 · 同一天里有一个「夹带提交」的直接后果

同一天的审计里发现 `bb1c7aa`（02:27）提交信息只写"提交"，
实际 **45 文件 / +2902 / −857**，跨 qss + Shell + SystemStatus + BdFlowLib + build 脚本 **5 个模块**。

> **这就是"没隔离 + 事后分不清"的最终形态**：一个提交里混了 5 个模块的改动，
> 事后只能整批接受或整批回退。

**证据等级**：**A（实测）** —— 提交号与统计数字是当时 `git show --stat` 出来的。

---

## 边界：什么时候不用开 worktree

| 情况 | 要不要隔离 | 为什么 |
|---|---|---|
| 改源码（`.cpp/.h/.ui/.qss`）| ✅ **必须** | 越界检查的前提 |
| **只读任务 / 只写新文件（不进 git）** | ❌ **不用** | 没有"谁改的"问题 |
| **单人在主仓库改，且没有其他改动** | ⚠️ **看情况** | `git status` 干净时也能分，但**一旦有别人的改动就失效** |
| 改配置文件（`.json`/`.pro`）| ✅ **必须** | 也算源码，同一条判据 |

**代价（必须承认）**：
- **建 4.1 秒 / 占 28 MB**（共享 `.git` 对象库，不复制）——
  小任务里这个开销占比不低
- **`--allow-dirty` 是必需的**：不加会被"工作区不干净"拒掉，
  但加了就**放行了一个脏工作区**，于是"谁改的"又回到起点（只是换了个位置）
- **`workspace-drop --force` 是不可逆的**（改动全部消失）——
  这是设计意图（"可回退的终极形式"），但也意味着**误用一次就没了**

---

## 正例：应该这样写

```bash
# ✓ 动手前第一件事，不是改完再补
orchestrate.py workspace N --repo <主仓库> --allow-dirty

# ✓ 改完立刻过闸（不要等到交活才查）
orchestrate.py workspace-check N
#   exit=0 → 没越界，继续
#   exit=8 → 越界了，先回退那个文件再继续

# ✓ 真的搞砸了才 drop（这是不可逆的，drop 前先想清楚）
orchestrate.py workspace-drop N --force
```

**关键**：**`workspace-check` 要在每轮改完就跑，不是收工时跑一次** ——
越界越早发现越便宜，等收工时才发现，前面几轮都建在错的基线上。

