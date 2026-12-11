# 层数熔断

> **所属**：acas-scope · 范围授权
> **总管**：见 `../../SKILL.md`

# 层数熔断：depth > 8 不许再派活

> 从 SKILL.md 拆出（按主题，一条机制一篇）。**怎么做**看这里，**什么时候用**看 SKILL.md。

## 层数熔断：`depth > 8` 就不许再派活

```bash
orchestrate.py depth <节点>                        # 看当前层数
orchestrate.py depth <节点> --inc --why "执行方说要再派一个"
```

**它解决什么**：执行方交回"还要再派一个 agent 去做 X"是最容易跑飞的。
我的「做不了就跳过、继续做下一件」循环**原本没有任何层数限制**。

**层数什么时候加**：执行方交回「还要再派一个」时，控制端 +1。
**正常一轮（改完就报）不加。**

**和 autoloop 的差别**：它把 `MAX_HOPS = 8` 写在 `decide.ts:46`（**硬编码，不可配**），
而且 `parseEvent` 与 schema **都不校验 hops 上限**（`protocol/validate.ts:67`）——
**外部来源可以自己发 `hops: 9` 让自己被熔断，也可以从 0 重开绕过**。

**我改成**：给节点存一个 `depth` 整数，**只由控制端写**，执行方无权修改。
超了 `dispatch-note` 直接 `exit=8` 拒绝生成派单。

> **这两处引用的原文都在 `06-research/features/research-six-projects/FEATURE.md`**（对 autoloop / OMA 的转录）。
> ⚠️ 我**没有克隆 autoloop 仓库**核对 `decide.ts:46` 那一行 —— 所以这里是 **C 级（转录）**，不是 A 级。

---

## 怎么验：三件事必须一起测

```bash
# ① 正常值：depth=0，能生成派单
orchestrate.py depth N --inc --why "test"      # → 1
orchestrate.py dispatch-note N --write /tmp/n.md   # 期望 exit=0

# ② 到 8：边界，仍能派
for i in $(seq 1 7); do orchestrate.py depth N --inc --why "t$i"; done
orchestrate.py depth N                          # 期望输出 8
orchestrate.py dispatch-note N --write /tmp/n.md   # 期望 **exit=0**（8 不超）

# ③ 到 9：必须被拒
orchestrate.py depth N --inc --why "第 9 层"
orchestrate.py dispatch-note N --write /tmp/n.md   # 期望 **exit=8**
```

**关键判据**：`> 8` 才熔断，**`= 8` 必须放行**（差一错误最容易出现在这里）。

### ⚠️ 实测结果与上文不一致（2026-12-12，必须如实写）

**我在临时节点上跑了边界测试，结果是这样的**：

| depth | `dispatch-note` exit | **真实拒绝理由** |
|---:|---:|---|
| 0 / 1 / 7 / 8 | 6 | **「契约还不是 active（当前 draft），先批准再派单」** |
| **9** | 6 | **「下一手归人」（= depth 熔断生效）** |

**两个结论**：

1. **depth 熔断确实在 `>8` 触发** —— 只有 depth=9 那次的拒绝理由里出现了熔断；
2. **但「depth=8 放行」我证明不了** —— 契约闸门排在 depth 前面，
   临时节点是 `draft`，`depth=0/1/7/8` 全被契约闸门挡住，
   **根本走不到 depth 判定那一步**。

**要证明「8 放行」，必须先把契约批成 `active`**（`contract-active --by-user`），
而那是**用户唯一的权限**，测试里不能自批。

> **所以这一节的上半段（①②③ 的期望值）是「设计意图」，
> 不是「实测通过」。** 我把两者分开写，不让读者误以为验过了。

**证据等级**：
- **A（实测）**：`depth` 命令存在；`>8` 在 9 时触发熔断；契约闸门优先于 depth
- **C（文档/设计）**：`=8 放行` —— **未实测**，因为需要用户批契约

---

## 反例：我犯过的错

### 反例 1 · 「没有上限」的循环，一开始根本看不出来

`ACAS` 之前的「做不了就跳过、继续做下一件」循环，
**设计时完全没有 depth 概念** —— 因为**正常任务是线性的**（派一次、收一次、完事）。

**问题只在一种情况下出现**：执行方交回「我还要再派一个」。

**那个场景我直到读 OMA 的 `MAX_HOPS = 8` 才想到。**

> **教训**：**「正常路径不需要」不等于「不需要」。**
> 递归是低频但高破坏的路径 —— 它不出现的时候，你永远不知道缺了约束。

**证据等级**：**A（实测）** —— 这句话本身基于
`research-six-projects/FEATURE.md` 里对 OMA 的转录（`MAX_HOPS = 8` / `> 8` 才熔断）。

---

## 边界：什么时候**不**该加 depth

| 情况 | 该不该 +1 | 为什么 |
|---|---|---|
| 执行方说「还要再派一个 agent 做 X」 | ✅ **+1** | 真的多了一层 |
| 执行方**换了实现方式**重试 | ❌ **不加** | 同一层，不是新层 |
| 执行方**拆成两个子任务并行** | ⚠️ **看情况** | 并行不加（同层）；串行嵌套要加 |
| 控制端自己**再开一个节点** | ❌ **不加** | 那是新节点，不是子层 |

**代价（必须承认）**：
- 阈值 `8` 是**抄 OMA 的**，我没有数据支撑「8 比 5 或 12 好」
- 加 depth 需要**人记得在正确时机调 `--inc`** —— 没调就等于没有熔断
- **`destination` 只由控制端写**：如果控制端自己被绕过（比如人手动改 `state.json`），熔断就失效

---

## 正例：应该这样写

```bash
# ✓ 收到「还要再派一个」时，先加层再派
orchestrate.py depth <节点> --inc --why "执行方要再派一个做 UI 校验"

# ✓ 派单前确认没超（dispatch-note 内部会查，但先看更清楚）
orchestrate.py depth <节点>          # 若显示 9，别派了

# ✓ 超了要留档，不是静默不派
orchestrate.py skip <节点> --item "子任务 X" \
    --reason blocked \
    --why "depth 已到 9，按层数熔断不再派" \
    --tried "depth <节点> → 9"
```

**关键**：**熔断要留痕**（`skip --reason blocked`），
否则「没派」和「忘了派」在台账上分不清。
