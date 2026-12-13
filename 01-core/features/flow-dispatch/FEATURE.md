# 流程 3-8 步（要草案/审/批/派单/验收/收尾）

> **所属**：acas-core · 契约内核
> **总管**：见 `../../SKILL.md`

# 流程 第 3-8 步：要契约草案 / 审 / 批 / 派单 / 验收 / 收尾

> 从 SKILL.md 拆出（按主题，一条机制一篇）。**怎么做**看这里，**什么时候用**看 SKILL.md。

### 第 3 步 · 派单：要求执行方先交契约草案

**先判断：契约是不是已经有人写好了？**

| 情况 | 怎么做 |
|---|---|
| **用户已给出契约文件** | **`contract-import` 导入**（不要重新起草） |
| 没有契约 | 让执行方 `contract-draft` 起草 |

```bash
# 情况 A：用户已指定契约文件
python scripts/orchestrate.py contract-import <节点> \
    --from docs/CONTRACT-XXX.md \
    --paths "src/a.cpp,src/a.h" \
    --done "编译 error=0|该页仍能打开"
```

> **`--paths` / `--done` 强烈建议显式给。**
> 2026-12-06 实测：不显式给时靠正则从 markdown 猜，**把「不许改 `.cpp/.h/.ui`」抽成了可改路径** —— 完全相反。
> 正则只作兜底，猜错要核对。

`contract-import` 会做三件事：
1. 解析契约 → 写进 `state.json`
2. 生成 `01-契约/CONTRACT.md`
3. **据契约反推 `00-需求/BRIEF.md`**（`用户原话` 那段仍需人补）

```bash
# 情况 B：没有契约，让执行方起草
python scripts/orchestrate.py contract-draft <节点> --paths ... --done ...
```

派单正文必须含这三段（缺一段就会被自己的闸门拒）：

```markdown
【你不能做什么】
- 不许改 allowed_paths 之外的文件
- 不许自己把契约改成 active（改不动，会报错）
- 不许跳过验收就报完成

【你必须先交契约草案】
contract-draft <节点> --paths ... --done ... \
  --rationale ... --risks ... --assume ... \
  --strict "..." --advisory "..." --ignored "..."

【怎么算完成】（这几条抄自本 skill 的验收段）

【你判断，不要顺着我说】
```

**完成标准**：派单里三样齐全。**缺"不要顺着我说"这行 → 它不会纠正你的错误前提。**

### 第 4 步 · 审契约（重点挑四件事）

```bash
python scripts/orchestrate.py contract-review <节点>
```

机器查形式，**人工必须挑这四件**：

| # | 挑什么 | 不过就退回 |
|---|---|---|
| 1 | `allowed_paths` 有没有**漏** | 少了会被闸门拒，白跑一轮 |
| 2 | `allowed_paths` 有没有**多** | 多了就有越界空间，**最危险** |
| 3 | `done_when` 真能证明"需求满足了"吗 | 不是"改完了" |
| 4 | `risks` 里有没有"其实很严重但说成小问题"的 | |

**常见的"漏"**：改 `.cpp` 删了槽 → 必然要动 `.h` 声明；删控件 → 必然要动构造函数里的注册。

### 第 5 步 · 批准（用户批，或 Agent 自批但留痕）

```bash
# 用户批
python scripts/orchestrate.py contract-active <节点> --by-user

# Agent 自批（必须给 --why + --risk + --revert，缺一条 exit=9）
python scripts/orchestrate.py contract-active <节点> \
    --by-agent manager \
    --why  "同一轮内发现漏了 .h，属增补范围" \
    --risk "只多改一个头文件，改错影响本模块编译" \
    --revert "git reset --hard <基点 sha>"
```

**自批的闸门（2026-12-06 **二次修订后**）**：

**次数上限、路径上限、禁删除 —— 这三条都已去掉。**
只剩一条硬要求：**`--why` + `--risk` + `--revert` 三样必须齐，缺一条 `exit=9`**。

> ⚠️ **这一页原先写「四道硬上限：≤3 次 / ≤12 路径 / 不含删除」—— 那是过期结论。**
> 源码 `orchestrate.py:1577` 原文：「**去掉了次数上限和路径上限、放开删除动作。**」
> 理由：原来的限制会让「删控件」这类任务**永远做不了** —— 删除本身就是任务内容。
>
> **新原则**：不再事前拦，改为「**事后可查 + 可回退**」。
> 唯一保留的硬闸门是**真不可逆**（`push --force` / `reset --hard` / `drop table`）
> → `exit=8` 必须人批。

**完成标准**：状态变成 `active`。

### 第 6 步 · 派单并确认真的送达

**"看起来成功"是最常见的假象**：点击成功、接口返回 ok，但对方根本没收到。

**完成标准**（两条同时满足）：
- [ ] 对方轮次 +1（不是"我点了发送"）
- [ ] 没有意外新增会话（想投进已有会话却新开了 = 分叉）

### 第 7 步 · 验收（三查，缺一条不算审过）

```bash
# ① 改了什么 + 是否越界
python scripts/orchestrate.py review-paths <仓库> --expect <白名单>

# ② 提交信息说清了吗
git -C <仓库> log --oneline -5

# ③ 工作区干净吗
git -C <仓库> status --porcelain
```

再核三件内容：

| # | 核什么 | 不过就退 |
|---|---|---|
| 1 | 它说做了的，**有证据吗**（编译 error 数 / 产物时间戳 / 行号） | 只有"已完成"三个字 → 退 |
| 2 | 它说没做的，**是不是该做**（拿"被打断"当理由跳过验证 = 不合格） | 退 |
| 3 | 它有没有**多做**（顺手重构、改别的文件、造假凑数） | 退 |

**完成标准**：三查 + 三核全部有输出记录。

### 第 8 步 · 记分与收尾

```bash
python scripts/orchestrate.py trust-tables          # 看惩罚/加分表
python scripts/orchestrate.py trust <agent>         # 看历史
```

越界会被**自动扣分**（`review-paths` 检出越界时自动记）。
需要人工判定的扣分**必须有独立 agent 复核**（不能自己和执行方互判）。

---

## 怎么验：六步各一条命令，缺一步就卡住

```bash
# 第 3 步：契约草案（或导入）
orchestrate.py contract-draft N --paths a/b.py --done "① x|② y" \
    --rationale r --risks k --assume a \
    --strict "s::t" --advisory "a" --ignored "i::t"
#   或：orchestrate.py contract-import N --from doc.md --paths ... --done ...

# 第 4 步：机器筛形式 + 人挑四件事
orchestrate.py contract-review N        # exit=5 = 有拦路问题（正常驳回）

# 第 5 步：批准（用户批或 Agent 留痕自批）
orchestrate.py contract-active N --by-user
#   或 --by-agent X --why w --risk k --revert "具体回退命令"

# 第 6 步：派单 + 确认送达
orchestrate.py dispatch-note N          # 生成正文；含「不要顺着我说」才算齐

# 第 7 步：三查（路径越界必须机器判）
orchestrate.py review-paths <仓库> --expect "<白名单>"

# 第 8 步：记分
orchestrate.py trust <agent>
```

**关键判据**：
- 第 4 步 `exit=5` **是正常驳回**，不是失败（见 `contract-us` 的退出码语义）
- 第 6 步「送达」**只认轮次 +1**，不认"它说收到了"
- 第 7 步必须用 `review-paths`（机器），不能靠眼看 `git diff`

**证据等级**：
- **A（实测）**：六条命令全部存在（`--help` 逐个跑过）：
  `contract-draft` / `contract-import` / `contract-review` /
  `contract-active`（参数含 `--by-user`/`--by-agent`/`--why`/`--risk`/`--revert`）/
  `dispatch-note` / `review-paths`（参数 `--expect`/`--agent`）/ `trust`

---

## 反例：这一页自己有两处过期/写错的命令

### 反例 1 · 文档写「自批四道硬上限」，源码说「已去掉」（本页 2026-12-14 修）

原文档：「**自批的四道硬上限**：≤3 次 / ≤12 路径 / 不含删除 / 必须写 why+risk」

**源码 `orchestrate.py:1577` 原文**：

> **去掉了次数上限和路径上限、放开删除动作。**
> 原来的 ≤3 次 / ≤12 路径 / 禁删除，会让"删控件"这类任务永远做不了 ——
> 因为删除本身就是任务内容。

> **这是「结论被推翻后旧结论还留在文档里」的典型**（正是 `ref-gotchas` 第五组）。
> 而且它更隐蔽：**旧结论看起来像"约束"，读的人会以为自批很安全**，
> 实际那三条已经不存在了。

**已修**：改成「只剩 `--why`/`--risk`/`--revert` 三样必须齐」。

**证据等级**：**A（实测）** —— 源码两处（L1577 说明 + L1617「旧设计」注释）都读了。

### 反例 2 · 派单模板里写的 `node-contract-draft` 不存在

原文档派单模板里写：

```
【你必须先交契约草案】
node-contract-draft <节点> --paths ...
```

**43 个子命令里没有 `node-contract-draft`**，真名是 `contract-draft`。

> **让执行方照抄一个不存在的命令，等于让它第一步就卡住。**
> 这和 `git add -S` 是同一类 —— **凭印象写命令**。

**已修**：改成 `contract-draft`。

**证据等级**：**A（实测）** —— `orchestrate.py --help` 的 43 个子命令里逐个找过。

---

## 边界：什么时候可以跳过某几步

| 情况 | 可跳过 | 说明 |
|---|---|---|
| 用户已给契约文件 | 跳过「起草」，用 `contract-import` | 但 `--paths`/`--done` 强烈建议显式给 |
| **用户当轮在线** | 用 `--by-user`，不用自批 | 用户批是最强的授权，自批只是没用户时的兜底 |
| 只读任务 | 全流程都可跳 | 第 1 步的三问第一问就把它挡掉了 |
| **`done_when` 只有 1 条** | ❌ **不能跳**，必须补到 2 条 | `contract-review` 会拦（P1 done_when 少于 2 条）|

**代价（必须承认）**：
- **第 6 步「确认送达」依赖外部信号**（轮次 +1），
  如果通道本身坏了，**这一步会一直卡住**
- **自批去掉上限后，一个人可以无限次给自己批** ——
  靠的是事后可查（`--why`/`--risk`/`--revert` 留痕），不是事前拦
- **第 7 步的三查里，只有第 1 查机器化**（`review-paths`），
  另外两查（提交信息、内容）还得人看

---

## 正例：一条完整的门到门派单

```bash
# ① 起草（执行方）
orchestrate.py contract-draft qss-fix --paths resources/qss/ \
    --done "① 三个色补进 PARTS|② 编译 error=0" \
    --rationale "用户指出的 3 个未定义色" --risks "改错会影响 5 个页面" \
    --assume "modules.qss 是唯一样式入口" \
    --strict "不许动 .cpp::用户要求" \
    --advisory "优先复用现有 PARTS 结构" \
    --ignored "本轮不改 .ui::用户说了"

# ② 评审
orchestrate.py contract-review qss-fix      # exit=5 → 按提示改完重交

# ③ 批准（无用户时留痕自批）
orchestrate.py contract-active qss-fix --by-agent manager \
    --why "本轮无用户派单" --risk "5 个页面受影响" \
    --revert "git reset --hard abc1234"

# ④ 派单
orchestrate.py dispatch-note qss-fix --write r3-note.md
grep -c '不要顺着我说' r3-note.md       # 期望 1（缺这句它不会纠正我的错前提）

# ⑤ 验收（三查）
orchestrate.py review-paths <repo> --expect "resources/qss/"
```

**关键**：**第 ④ 步的 `grep -c '不要顺着我说'` 是最省的验收** ——
缺这一句，执行方不会纠正我给错的前提，整轮可能建在错的基线上。

