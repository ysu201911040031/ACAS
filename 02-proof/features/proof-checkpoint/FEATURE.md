# 检查点与回滚

> **所属**：acas-proof · 举证验收
> **总管**：见 `../../SKILL.md`

# 检查点：可回滚，基线永不被裁

> 从 SKILL.md 拆出（按主题，一条机制一篇）。**怎么做**看这里，**什么时候用**看 SKILL.md。

### 11 检查点：可回滚，且基线的永远不会被裁掉

```bash
python scripts/orchestrate.py checkpoint <节点> --label base --note "契约批准后"
python scripts/orchestrate.py checkpoints <节点>
python scripts/orchestrate.py rollback <节点> --to base --force
```

**什么时候拍**：契约批准后（基线）/ 每完成一件 / merge 前。

**保留策略**：最近 10 个 + **基线永远保留**。

**指纹 = 快照内容 + 产生它的代码版本**（`VERSION` + `orchestrate.py` 的 sha256）。

> **为什么要加代码版本**：autoloop 的重建指纹只含 `evolve.ts`（投影）+ `credentials.ts`
> + `master.key`，**不含 `decide.ts`（决策）**。后果是
> **修好一个决策 bug 后，旧日志里被污染的行原封不动留着** —— 因为「重建」不会触发。
>
> 我的场景：`orchestrate.py` 一个文件既是投影也是决策。
> 如果指纹只看快照内容，「同一份快照在 v1.10 和 v1.11 下含义不同」就抓不出来。

`rollback` 时会对比代码版本，变了就警告：
> ⚠ **代码版本变了**：快照产生时 1.10（…）／现在 1.11（…）
> 旧数据可能含旧版本的 bug 污染行。回滚后建议跑一次 checkpoint 拍新快照。

**`rollback` 只回滚元数据**（契约/台账/跳过/预算），**不动磁盘文件**。
文件改动要用 `git checkout` 或 `workspace-drop`。

> 为什么不合并成一件事：元数据回滚和文件回滚是两种风险，
> 混在一起会让人不敢用。

**进阶概念（原 12~19 条）** 见 SKILL.md 索引里的「条款三档 / 信任分 / 该不该拆子代理」：
条款三档 / 多方商讨 / 信任分 / 拆子代理 / 增补路径 / 工作目录 / 举证依据。

**最常用的三条**：条款三档（🔴S 违反即不合格 / 🟡A 可商量但要三条证据 / ⚪I 不算违反）、
信任分（初始 80，<40 冻结不派）、举证依据（`claim` 硬闸门）。

---

## 怎么验：四条，重点是"基线不被裁"和"代码版本变了会警告"

```bash
# ① 拍基线
orchestrate.py checkpoint N --label base --note "契约批准后"

# ② 列出来（能看到 label / 时间 / code_sha256）
orchestrate.py checkpoints N

# ③ 连拍 15 个，验证「只留 10 个 + 基线永远在」
for i in $(seq 1 15); do orchestrate.py checkpoint N --label "r$i"; done
orchestrate.py checkpoints N
#   期望：base 还在（不被裁），且其它只剩最近 10 个

# ④ 回滚
orchestrate.py rollback N --to base --force
```

**关键判据**：
- ③ 的 `base` **必须还在** —— 这是"基线永不被裁"的唯一可观测证明
- ④ 回滚时若 `orchestrate.py` 变了，**必须打警告**（下面有实测依据）

**实测结果（2026-12-14）**：

```
拍 base 后连拍 r1..r15
→ state 里剩：['base','r6','r7','r8','r9','r10','r11','r12','r13','r14','r15']
   共 11 条 = base 1 个 + 最近 10 个
   r1..r5 被裁掉 ✅
```

**两条都成立**：base 没被裁，除它之外只留 10 个。

**⚠️ 一个容易踩的前置条件**：`work-init` **只建目录，不往 state 注册节点**。
节点是由 `contract-draft` 创建的 —— 少了这一步，`checkpoint` 会报
`exit=3 没有节点`（本机实测）。

**证据等级**：
- **A（实测）**：`checkpoint` / `checkpoints` / `rollback` 三命令都存在，
  参数（`--label/--note/--keep`、`--to/--why/--force`）从 `--help` 原文抄的
- **A（实测）**：指纹实现真实存在 —— `orchestrate.py:2733` 算
  `sha256(Path(__file__).read_bytes())[:16]`，`L2824` 在 rollback 时对比
- **A（实测）**：保留策略符合预期（base + 最近 10 个，见上面那次实跑）

---

## 反例：为什么指纹里必须含「代码版本」

### 反例 1 · autoloop 的指纹漏了"决策"那一半

（转录自 `06-research` 对 autoloop 的分析）

autoloop 的重建指纹只含 **`evolve.ts`（投影）+ `credentials.ts` + `master.key`**，
**不含 `decide.ts`（决策）**。

**后果**：**修好一个决策 bug 后，旧日志里被污染的行原封不动留着** ——
因为「重建」不会触发。

> **在 ACAS 这里更严重**：`orchestrate.py` **一个文件既是投影也是决策**
> （既算分又定规则）。如果指纹只看快照内容，
> 「同一份快照在 v1.10 和 v1.11 下含义不同」这件事就**抓不出来**。

**证据等级**：**C（转录）** —— 来自 `06-research` 对 autoloop 的分析，
**我没有克隆 autoloop 仓库核对 `evolve.ts` / `decide.ts` 的分工**。

### 反例 2 · 我一开始想「快照内容 + 代码版本」合成一件事

`checkpoints` 里每条其实存了**两个**独立信息：
- 快照内容（契约/台账/跳过/预算的当时值）
- `code_sha256`（产生它时 `orchestrate.py` 的前 16 位）

**如果只存一个"综合指纹"，就没法在回滚时告诉人「是内容变了还是代码变了」。**

> 存两个分开的字段，才使得 `rollback` 能打出那句：
> 「⚠ 代码版本变了：快照产生时 1.10 ／现在 1.11」。

**证据等级**：**A（实测）** —— `entry["code_sha256"] = code_sha` 在
`orchestrate.py:2740`，回滚对比在 `L2824`。

---

## 边界：什么时候不该拍检查点

| 情况 | 该拍吗 | 为什么 |
|---|---|---|
| 契约刚批准（基线）| ✅ **必须** | 这是唯一的"干净起点" |
| 每完成一件有产出的事 | ✅ **该** | 出问题能退一小步 |
| merge 前 | ✅ **该** | 合并前留个可回退点 |
| **只是读了个文件 / 看了下状态** | ❌ **不该** | 没变化，拍了也是重复内容 |
| **同一秒内连拍两次** | ❌ **不该** | 内容一样，只会把老快照挤出去 |

**代价（必须承认）**：
- **`rollback` 只回滚元数据，不动磁盘文件** ——
  这是刻意设计（两种风险不混），但意味着**回滚后代码还是错的**，
  文件要另用 `git checkout` 或 `workspace-drop`
- **保留策略会裁掉老快照**（除基线外只留最近 10 个）——
  如果一个 bug 是 12 步之前引入的，**那个快照已经被裁了**
- `--keep` 可以改保留数，但**基线的"永远保留"没有对应的取消开关**

---

## 正例：应该这样写

```bash
# ✓ 契约批准后立刻拍基线，label 用一个固定名字
orchestrate.py checkpoint N --label base --note "契约批准后，改动前"

# ✓ 每完成一件拍一次，label 带轮次
orchestrate.py checkpoint N --label "r3" --note "补完 qss 三个色"

# ✓ 回滚前先看 code_sha256 有没有变（变了要先想清楚）
orchestrate.py checkpoints N

# ✓ 回滚元数据（文件要另外处理）
orchestrate.py rollback N --to base --force
git checkout -- <文件>        # 文件靠这个，不是靠 rollback
```

**关键**：**`rollback` 和 `git checkout` 是两件事，必须都做** ——
只回滚元数据会让"台账说改回去了、代码还是错的"，比不回滚更危险。

