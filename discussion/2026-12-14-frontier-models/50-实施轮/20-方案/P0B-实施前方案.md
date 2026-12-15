# P0-B 实施前方案（想清楚再动手）

> 2026-12-15 00:54
> 用户要求：「P0-B 做啊，先考虑好」
> 本文件是**动手前的完整推演**，不是事后记录。

---

## 一、必须先纠正我自己的一个错误判断

**我上一条汇报说：「甲的上下文已耗尽（103K 输出、两次 compaction）」。**

**这是错的。实测：**

```
甲 097acb5c:  surfaceTokens 52,503 / 窗口 200,000 = 26.3%
```

**它只用了 26%，远没到 80%。**

真实情况是：它在一个 turn 里**连续触发两次压缩**（`compaction/start` 出现两次），
导致状态异常、卡住不动，**不是容量不足**。

**这个区分很重要**，因为：
- 如果是容量不足 → 该压缩或换会话
- 如果是压缩逻辑异常 → 压缩也救不了

**结论：甲的 26% 不需要压缩，但它的压缩循环是异常，需要人干预或换会话。**

---

## 二、`ensure_workdir` 的实际影响面（比我原先以为的小）

```bash
$ grep -n "ensure_workdir(" | grep -v "def ensure_workdir"
1064:  cmd_work_init       ← 唯一需要保护的地方
1557:  cmd_contract_draft
2024:  cmd_contract_import
```

**只有 3 个命令用，不是 4 个。**

而且 `cmd_work_init` 是**第一行**就调 `ensure_workdir`：

```python
def cmd_work_init(a) -> int:
    root = ensure_workdir(a.node, Path(a.base) if a.base else None, quiet=True)   # ← 第 1 行
    print(f"OK  工作目录：{root}\n")
    ...
    if n.get("workdir") != str(root):     # ← 1079 行才判断
        n["workdir"] = str(root)
```

**所以保护必须插在 1064 行之前**，不能等到 1079 行。

---

## 三、六种状态的处理表（核心设计）

| # | 账本 `workdir` | 旧目录状态 | 新 root vs 旧 | 处理 | exit |
|---|---|---|---|---|---|
| 1 | `None` | — | — | 允许，打印「新登记：X」 | 0 |
| 2 | 有值 | 存在 + 只有模板 | 不同 | 允许覆盖，打印「旧 → 新」 | 0 |
| 3 | 有值 | 存在 + 有非模板 | **相同** | 幂等，允许 | 0 |
| 4 | 有值 | 存在 + 有非模板 | **不同** | **拒绝**，打印旧路径+实质文件数 | **14** |
| 5 | 有值 | **不存在** | — | **拒绝**，提示失联 | **15** |
| 6 | 有值 | 任意 | 任意 + `--rebind --by-user --why` | 允许，记 `rebind_log` | 0 |

### 状态 5 是回应甲的反例

甲说：「移动硬盘没插 → `is_dir()` False → 命中'允许写入'规则 → 静默改写，回到原 bug」

**加上状态 5 后，`is_dir()` False 不再是"允许"，而是"拒绝"。**

### 状态 6 是回应乙的反例

乙说：「整盘迁移，旧目录已删 → 永久阻塞」

**`--rebind` 提供出路，但必须满足三个条件：**
1. `--by-user`（确认是人做的决定）
2. `--why`（记录理由）
3. **目标目录有 `.acas-node.json` 且 `node` 字段匹配**（证明"这是同一个节点"）

**第 3 条是关键**：不能随便指向一个目录就说是迁移。

---

## 四、`.acas-node.json` 的三个设计决定

### 决定 1：放在哪

```
work/<node>/.acas-node.json      ← 工作目录根，不是六个子目录
```

**为什么不在子目录**：`_real_in()` 只扫六个子目录，放根下**不会被误判为实质文件**。

**已验证**：`_real_in(sub)` 的 `sub` 是 `root / name`，其中 `name` 来自 `WORKDIRS`。
根目录的 `.acas-node.json` 不在任何 `WORKDIRS` 子目录里。

### 决定 2：内容

```json
{
  "node": "taskflow",
  "created_at": "2026-12-10 15:39:12",
  "acas_version": "v3"
}
```

**不存 workdir 路径**——因为迁移后路径会变，而节点身份不变。
**这正是"用节点身份判断归属，不用目录存在性"的落地**（乙的原话）。

### 决定 3：什么时候写

**在 `work-init` 建目录之后、写 `workdir` 之前。**

```python
root = ensure_workdir(...)          # 建了目录
_write_node_mark(root, node)        # ← 写标记
n["workdir"] = str(root)            # 写账本
```

**如果写标记失败**（磁盘满、权限），**不应该阻止 work-init**——
只打警告，因为标记是"未来迁移时用"，不是当前必需。

---

## 五、三个我必须先想清楚的边界情况

### 边界 1：`calib-flows-refactor` 的 `workdir` 是 None，但磁盘有 455 文件

**这是 2026-12-11 之前建的节点**，那时 `work-init` 还不写 `workdir`。

**如果按状态 1 处理（允许），会在错误的 cwd 下建新目录、把 `workdir` 写成错的。**

**处理**：状态 1 里加一个检查——**如果 cwd 算出的 root 已有实质文件**（用 `_real_in` 扫六个子目录），
提示「这个目录已有 N 个实质文件，但账本没登记 workdir。是补登记（`--adopt`）还是新建？」

**必须显式选择，不能默认。**

### 边界 2：下次 `work-check` 会不会因为新增 `--rebind` 而误判

**不会**——`--rebind` 是 `work-init` 的参数，`work-check` 不认。

### 边界 3：`contract-draft`（1557 行）和 `contract-import`（2024 行）怎么办

它们也调 `ensure_workdir`，也会建目录。

**但它们不写 `workdir`**（只有 `work-init`、`contract-draft` 的认领分支、`contract-active` 写）。

**所以本轮只改 `cmd_work_init`。** 那两处建目录但不改账本，不会造成"账本指向错处"。

**这是范围控制**：先堵最危险的那个口子，不做全面重构。

---

## 六、验证设计（按研究员的"三列反例表"）

| # | 输入 | 预期来源 | 入口 | 期望 |
|---|---|---|---|---|
| **B1** | 节点 workdir=None，root 空 | 状态 1：首次登记允许 | `work-init` | 0，`workdir` 写入 |
| **B2** | 已绑定 A（有实质文件），在 B 的 cwd 跑 | 状态 4：有内容不许覆盖 | `work-init` | **14** |
| **B3** | 已绑定 A（A 不存在），在 B 的 cwd 跑 | 状态 5：失联不自动改绑 | `work-init` | **15** |
| **B4** | B3 + `--rebind --by-user --why X` + 目标有标记 | 状态 6：节点身份验证 | `work-init` | 0，记 `rebind_log` |
| **B5** | B3 + `--rebind` 但目标**无**标记 | 防止随便指向 | `work-init` | 拒绝 |
| **B6** | 已绑定 A（只有模板），在 B 跑 | 状态 2：空壳可覆盖 | `work-init` | 0，打印旧→新 |
| **B7** | 已绑定 A（有实质），在 **A 的 cwd** 跑 | 状态 3：幂等 | `work-init` | 0 |
| **B8** | 节点 workdir=None，root 已有实质文件 | 边界 1：需显式选择 | `work-init` | 拒绝，提示 `--adopt` |
| **B9** | 全部上面跑完后 | 无回归 | `work-check` | 与改前一致（12/12/0） |

**B2 是核心**——它就是"照工具提示操作导致覆盖"那个闭环的堵点。
**B8 是新增的**，因为我想到了 `calib-flows-refactor` 这个真实反例。

### 蜕变测试（研究员建议）

| 关系 | 怎么测 |
|---|---|
| 「换 cwd 后登记值不变」 | 在 A 的 cwd 和 B 的 cwd 各跑一次，`state.json` 的 `workdir` 必须都是 A |
| **加一条硬预期** | 「A 有实质文件时，登记值必须是 A」（不依赖 cwd） |

---

## 七、改动清单（预估）

| # | 文件 | 改什么 | 行数 |
|---|---|---|---|
| 1 | `orchestrate.py` | 新增 `_write_node_mark()` / `_read_node_mark()` | +25 |
| 2 | `orchestrate.py` | 新增 `_decide_rebind()` 六状态判断 | +45 |
| 3 | `orchestrate.py` | `cmd_work_init` 开头插入保护 | +15 |
| 4 | `orchestrate.py` | `work-init` 参数加 `--rebind` / `--by-user` / `--why` / `--adopt` | +5 |
| 5 | `ref-commands/FEATURE.md` | 退出码表加 14/15 | +2 |
| 6 | `QUICKSTART.md` | 加"迁移场景"用法 | +4 |

**预计 +96 行**，比 P0-A 略小。

---

## 八、我不确定的三件事（需要你或乙确认）

### 不确定 1：`--adopt` 这个参数名

场景：`calib-flows-refactor` 那种"目录已有内容但账本没登记"。
我说叫 `--adopt`（收编），乙的方案里没提这个。

**要不要换个名字？** 或者干脆要求先手工改 `state.json`（但那违反"不许手改账本"的原则）。

### 不确定 2：`rebind_log` 放哪

- 跟 `extend_log` 平级（`n["rebind_log"]`）
- 还是塞进 `review_log`（`action: "rebind"`）

**我倾向独立字段**，因为语义不同（一个是改范围，一个是改位置）。

### 不确定 3：要不要同时改 `contract-active`（1669 行）

它也用 cwd 拼 root 并写 `workdir`，但它前面有 `BRIEF.md` 存在性检查兜着。

**我倾向本轮不改**（范围控制），但如果要改，多个 10 行。

---

## 九、我的判断：现在就做

**理由：**
1. 设计已经想清楚（六状态、三个边界、九个用例）
2. 影响面比预想小（`ensure_workdir` 只有 3 处调用，本轮只改 1 处）
3. P0-A 的方法论可以直接复用（先红后绿、A8 式验证、临时副本）
4. **它堵的是一个"照工具提示操作就会踩"的闭环**，风险高于收益

**我会：**
1. 先备份
2. 写代码
3. 跑 B1–B9 九个用例
4. 跑四个自检
5. 交报告

**你先看这份方案，如果有异议现在说。没有的话我就动手了。**
