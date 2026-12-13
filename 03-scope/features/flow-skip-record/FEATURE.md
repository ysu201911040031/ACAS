# 跳过留档

> **所属**：acas-scope · 范围授权
> **总管**：见 `../../SKILL.md`

# 做不了的跳过留档，不要停下等人

> 从 SKILL.md 拆出（按主题，一条机制一篇）。**怎么做**看这里，**什么时候用**看 SKILL.md。

### 5 做不了的**跳过留档**，不要停下等人

```bash
python scripts/orchestrate.py skip <节点> --item "btn_x" \
    --reason no-evidence --why "拿不出等价入口的 文件:行号" \
    --tried "查了 3 个目录，grep 0 命中"
```

**三种原因**（必须选一个）：

| reason | 含义 |
|---|---|
| `no-evidence` | 拿不出验收要求的证据 |
| `blocked` | 依赖外部条件没就绪（桥接不通 / 别人没提交） |
| `out-of-scope` | 需要动契约外的文件 |

```bash
python scripts/orchestrate.py skips <节点>      # 看清单
python scripts/orchestrate.py unskip <节点> --item "btn_x"   # 后续做掉了
```

**跳过 ≠ 失败。跳过 = 记一笔、继续做下一件。**
收工时 `work-check` 会把它们列进未闭环清单。

---

## 怎么验：三种原因一个都不能漏填

```bash
# ① 三种 reason 都必须是合法值（写错会被 argparse 拒）
orchestrate.py skip N --item x --reason no-evidence --why w --tried t
orchestrate.py skip N --item y --reason blocked     --why w --tried t
orchestrate.py skip N --item z --reason out-of-scope --why w --tried t

# ② 写错 reason 必须被拒（exit=2）
orchestrate.py skip N --item w --reason whatever --why w --tried t

# ③ 登记完 skips 必须能列出来
orchestrate.py skips N          # 期望出现 x / y / z 三条

# ④ unskip 之后不再出现在清单里
orchestrate.py unskip N --item x --note "后续做掉了"
orchestrate.py skips N          # 期望只剩 y / z
```

**关键判据**：`--reason` 的取值是**闭集**（`{no-evidence, blocked, out-of-scope}`），
argparse 会直接拒非法值 —— 这比「文档里说必须选一个」可靠。

**证据等级**：
- **A（实测）**：`skip` / `skips` / `unskip` 三个子命令的 `--help` 都跑过，
  参数名与原因枚举**从 `--help` 原文抄的**。
- **A（实测）**：`skip` 还支持 `--next`（文档原先没写，本轮补上）。

---

## 反例：跳过不写理由，等于没跳

### 反例 1 · 空着不留档，`work-check` 直接判不合格

`work-check` 的判据里有一条：**某一项目录确实不适用时，必须放 `SKIP.md` 写明为什么**。
空着会被直接拒（见 `proof-failure` 同表最后一行）。

> **后果不是「扣分」，是「流程走不完」** —— 收工时 `work-check` 过不了，
> 节点永远不算完备。

**证据等级**：**A（实测）** —— 这条判据在 `proof-failure` 里也有，
且 `skip` 命令的 `--reason` 是**必填**（`--help` 里没有方括号包着它）。

### 反例 2 · 把「跳过」当「失败」记

**跳过和失败是两件事，混记会导致收工时看不出真实进度。**

| 记成什么 | 收工时看到 | 实际含义 |
|---|---|---|
| 跳过（`skip --reason`）| 未闭环清单里**带原因** | 有理由地没做 |
| 失败（不记）| **什么都不显示** | 做了但没成，且**无痕迹** |

> **「什么都不显示」是最糟的一档** —— 它和「根本没做这一项」在台账上无法区分。

**证据等级**：**B（强推断）** ——
依据是 `skip` 的三种 reason 设计意图（三种都指向"外部原因"，不含"做失败了"），
以及 `work-check` 会把 skips 列进未闭环清单这一实现行为。
**「失败该记在哪」我没有在代码里找到对应机制**，所以这条只标 B。

---

## 边界：什么时候不该用 `skip`

| 情况 | 该用 skip 吗 | 为什么 |
|---|---|---|
| 拿不出验收要求的证据 | ✅ `no-evidence` | 这是它的主用途 |
| 依赖外部没就绪（桥接/别人没提交）| ✅ `blocked` | 等得起就等，等不起就跳过继续 |
| 需要动契约外的文件 | ✅ `out-of-scope` | 别硬扩范围，记一笔 |
| **做错了、做失败了** | ❌ **不该用 skip** | 三种 reason 都指向"外部原因"，没有"我错了"这一档 |
| **不想做（嫌麻烦）** | ❌ **不该用 skip** | 那是偷懒，不是跳过 |
| 暂时跳过、等下就回来做 | ⚠️ 可以，但要配 `--next` | 写清「下一步谁做什么」，否则就忘了 |

**一句话**：**`skip` 记的是「这件事我做不了，原因是 X」，不是「我不想做」。**

**代价（必须承认）**：
- **没有「失败」这一档** —— 做失败了既不能 `skip`（原因对不上），
  也没有什么别的命令专门记。当前只能靠 `LOG.md` 手写。
- `--tried` 是**自由文本**，没有格式校验。
  写「查过了」和写「查了 3 个目录，grep 0 命中」在机器眼里一样 ——
  **要靠人审。**
- `unskip` 之后**原始跳过理由不保留在清单里**（只留 `--note`），
  所以「为什么当初跳了」这件事会丢。

---

## 正例：应该这样写

```bash
# ✓ 三种原因要选准，--tried 要写成可复核的形式
orchestrate.py skip N --item "btnStop 的等价入口" \
    --reason no-evidence \
    --why "拿不出等价入口的 文件:行号" \
    --tried "git grep -n 'stopBtn\|toolbar.*stop' -- '*.ui' '*.cpp' → 0 命中；查了 3 个目录"

# ✓ 明知道后续会做，就把 --next 写上（否则会忘）
orchestrate.py skip N --item "qss 补色" \
    --reason blocked \
    --why "等 B 模块提交后才能定色值" \
    --tried "git log --oneline -5 -- modules.qss → 最近一次是 3 天前" \
    --next "B 提交后把 3 个色补进 PARTS"

# ✓ 后续做掉了，unskip 并写清是在哪一轮补的
orchestrate.py unskip N --item "qss 补色" --note "r3 补完，见 commit <sha>"
```

**关键**：**`--tried` 写成「命令 + 输出」**，
和 `receipt` 的 evidence 要求一致 ——
「我查过了」在两边都不算证据（见 `proof-failure` 反例 2）。
