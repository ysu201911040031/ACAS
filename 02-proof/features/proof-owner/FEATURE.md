# 下一手归谁（三值）

> **所属**：acas-proof · 举证验收
> **总管**：见 `../../SKILL.md`

# 用「下一手归谁」代替状态枚举

> 从 SKILL.md 拆出（按主题，一条机制一篇）。**怎么做**看这里，**什么时候用**看 SKILL.md。

## 用「下一手归谁」代替状态枚举

```bash
orchestrate.py owner <节点>
```

**这不是状态，是从事实算出来的**（纯函数，所以永远不会和实际不一致）。

**三个值，不是两个**：

| 答案 | 含义 | 什么时候 |
|---|---|---|
| `agent` | agent 在推，**别打扰** | 已批准 + 还没交活 |
| `human` | **agent 推不动了** | 预算/层数超了、工作区失败 2 次、回收单改不好、**活交上来了等人验收** |
| `setup` | **流程还没启动** | 契约还是 `draft` / `review` |

> **为什么必须区分 `human` 和 `setup`**（2026-12-07 修的）：
> 原来只有两值，`state != active` 一律判 `human`。
> 后果：**刚创建的节点 owner 就是 human** → `dispatch-note` 直接拒绝，
> 连正常开工都做不到。
> 「还没轮到 agent」和「agent 推不动了」是两件事，混在一类语义就错了。

**判据（前者压过后者）**：

1. 预算超（turn>15）→ human　（**token 已不参与判定**，见 `limit-budget` 2026-12-12 变更）
2. 层数超（depth>8）→ human
3. 工作区失败 ≥2 次 → human
4. 回收单被拒 ≥3 次 → human
5. **契约不是 active → setup**（不是 human）
6. 已有回收单 → human（活交上来了）
7. **有 `open` 提案 → human**（等你采纳）
8. 其它 → agent

**顺序的道理**：「推不动」要压过「还没开始」。
一个 draft 但预算已超的节点，应该报 `human`（批了也没用），而不是 `setup`（让人以为批完就能跑）。

**接进两处硬闸门**：

| 命令 | `human` | `setup` |
|---|---|---|
| `dispatch-note` | `exit=6` 拒绝（推不动，别派）| `exit=6` 拒绝（先批准）|
| `contract-active` | `exit=6` 拒绝 agent 自批（用户亲批仍允许）| 不拦（这正是它该做的）|

**这条来自 AO 的设计精华**（`kanban.go:230` 的 `aoOwnsNextStep`）：
不穷举状态，只问「agent 还在推吗？人现在能推进吗？」

> ⚠️ **顺带纠正我自己的一个错**：我前面说 AO 看板是
> 「Working / Needs you / In review / Ready to merge」——
> **那是 README 宣传语，代码里已经不是了**（实际是
> `building/validating/needs_review/ready`，且 `needs_you` 在桌面端根本不存在）。
> **引用宣传语当设计依据，正是我自己文档里批评的错。**

**证据等级**：
- **A（实测）**：`dispatch-note` 在 `human` / `setup` 下都返回 `exit=6` —— 本文件
  `limit-depth` 的边界测试里实测到了（当时拒绝理由是「契约还不是 active」与
  「下一手归人」两条不同的行）
- **C（转录）**：`kanban.go:230` 的 `aoOwnsNextStep` —— 原文在
  `06-research/features/research-six-projects/FEATURE.md` 与
  `research-os-lessons/FEATURE.md` 的转录里，
  **我没有克隆 AO 仓库核对那一行**

---

## 怎么验：三值必须都能构造出来

```bash
# ① setup：新建节点（契约还是 draft）
orchestrate.py work-init N --base /tmp/t
orchestrate.py owner N          # 期望输出含「setup」或「还没轮到 agent」

# ② agent：契约批成 active、还没有回收单
orchestrate.py contract-active N --by-user --by 用户
orchestrate.py owner N          # 期望 agent

# ③ human：交一张回收单（活交上来了，等人验收）
orchestrate.py receipt N --file rc.json
orchestrate.py owner N          # 期望 human
```

**关键判据**：
- ① 的输出**不能**是 `human` —— 那正是 2026-12-07 修掉的 bug（刚建节点就归人）
- ③ 在 `receipt` 之后必须**立刻**变 `human`（不需要等别的条件）

---

## 反例：这一页的核心 bug 是「两值不够」

### 反例 1 · 刚创建的节点 owner 就是 `human` → 连开工都做不到

**2026-12-07**：原来 `owner` 只有两值（`agent` / `human`），
判据是 `state != active` → `human`。

**后果**：新建节点（契约必然还是 `draft`）**一创建就判 `human`**，
`dispatch-note` 直接 `exit=6` 拒绝 —— **正常的开工流程被自己的闸门卡死。**

> **根因不是判据写错，是语义分类少了第三类。**
> 「还没轮到 agent」（setup）和「agent 推不动了」（human）被塞进同一个值。

**证据等级**：**A（实测）** —— 修完后 `owner` 对 draft 节点输出
「还没轮到 agent —— 契约还没批，流程没启动」（本轮测试里实际看到过这行）。

### 反例 2 · 我拿 README 宣传语当设计依据

我原先写 AO 看板是「Working / Needs you / In review / Ready to merge」，
**那是 README 宣传语**；实际代码是 `building/validating/needs_review/ready`，
而且 `needs_you` 在桌面端**根本不存在**。

> **引用宣传语当设计依据，和「拿文档当基线」是同一个病。**
> 这一页保留这条自纠，因为它示范了「引用前先核代码」该怎么做。

**证据等级**：**C（转录）** —— 上面那个「实际是 building/validating/...」的说法
来自 `research-six-projects` 的转录，**我没有克隆 AO 仓库自己核**。

---

## 边界：什么时候三值也不够

| 情况 | 三值够不够 | 说明 |
|---|---|---|
| 正常流程（setup → agent → human）| ✅ 够 | 这是设计覆盖的主路径 |
| 多节点并行 | ✅ 够 | 每个节点各自算，互不影响 |
| **同一个节点有多个执行方** | ❌ **不够** | 分不清是「谁在推」—— 但 ACAS 现在是单执行方模型，此场景不存在 |
| **需要区分「人要做审批」和「人要做验收」** | ❌ **不够** | 都被归进 `human`，靠读 `reason` 才知道 |

**代价（必须承认）**：
- `human` 是个**筐** —— 预算超、层数超、活交上来了、有提案待采纳，全归一类。
  **要知具体原因必须读 `owner` 的明细输出**，不能只看三值。
- **纯函数算出来 ≠ 事实正确**：它算的是「按当前字段看该谁动」，
  如果字段本身被写错（比如有人手动改 `state.json`），`owner` 也会跟着错。

---

## 正例：应该这样用

```bash
# ✓ 派单前先问 owner，别自己判断「该不该派」
orchestrate.py owner N
#   agent  → 派
#   human  → 别派，读明细看是哪条触发的
#   setup  → 先走契约流程，别派

# ✓ 收工前扫一遍「卡在 human 但没人管」的节点
#   注意：ACAS **没有** `nodes` 子命令（43 个子命令里没有），
#   节点名要从 state.json 里取 —— 这是唯一的现成来源
python -c "
import json,pathlib
d=json.loads(pathlib.Path(r'01-core/scripts/state.json').read_text(encoding='utf-8'))
print('\n'.join((d.get('nodes') or {}).keys()))
" | while read n; do
    orchestrate.py owner "$n" | grep -q 'human' && echo "$n 等人处理"
done
```

**关键**：**`owner` 是纯函数，所以可以随时重算** ——
不要把它存成字段（存了就会和事实不一致）。

