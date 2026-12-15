# P0-B 实施完成记录

> 2026-12-15 01:00
> 用户要求：「P0-B 做啊，先考虑好」
> 实施者：主持人

---

## 一、先纠正我自己的一个错误判断

**我说过**：「甲的上下文已耗尽（103K 输出、两次 compaction）」

**实测**：

```
甲 097acb5c:  surfaceTokens 52,503 / 窗口 200,000 = 26.3%
```

**只用了 26%，远没到 80%。**

**真实原因是它在同一个 turn 里连续触发两次 `compaction/start`，状态异常卡住，不是容量不足。**

**这个区分很重要**：容量不足可以靠压缩解决，压缩逻辑异常压缩也救不了。

---

## 二、改了什么（+287 / -23 行，4 个文件）

### 新增三个函数（`orchestrate.py`）

| 函数 | 作用 |
|---|---|
| `_write_node_mark(root, node)` | 在工作目录根写 `.acas-node.json`，**不存路径**（迁移后路径变，节点身份不变） |
| `_read_node_mark(root)` | 读回标记，用于校验"这个目录是不是这个节点的" |
| `_decide_binding(n, root)` | 六状态判断：allow / conflict(14) / lost(15) / adopt(14) |
| `_dir_has_real(root)` | 复用 `_real_in`，不另写一份判据 |

### `cmd_work_init` 的保护插在 `ensure_workdir` **之前**

**为什么不能等到写 `workdir` 那一步**：
`ensure_workdir` 会 `mkdir()` 并写 README——那时**已经在错误位置建了目录**。
先建后拒，等于"拒绝了一个已经发生的副作用"。

### 新增四个参数

`--rebind` / `--by-user` / `--why` / `--adopt`

### `rebind_log` 独立字段

迁移必须留痕：`{at, from, to, by, why}`。
**不塞进 `review_log`**——语义不同：一个记契约状态迁移，一个记位置迁移。

---

## 三、九个用例，全部通过

| # | 场景 | exit | 期望 | 结果 |
|---|---|---:|---:|---|
| B1 | 节点不存在 + 空目标 | 0 | 0 | ✅ |
| **B2** | **已绑定A(有实质)，在B跑** | **14** | 14 | ✅ **核心** |
| **B3** | **已绑定但失联**（甲的反例） | **15** | 15 | ✅ |
| B4a | `--rebind` 缺 `--why` | 2 | 2 | ✅ |
| **B5** | **`--rebind` 但目标无节点标记** | **2** | 2 | ✅ |
| B4 | `--rebind` + 标记正确 | 0，记 `rebind_log` | 0 | ✅ |
| B6 | 旧目录只有模板 | 0，打印旧→新 | 0 | ✅ |
| B7 | 幂等（在已绑定目录重跑） | 0 | 0 | ✅ |
| **B8** | **workdir=None 但目标有实质文件** | **14**，提示 `--adopt` | 14 | ✅ |
| B8b | `--adopt` 放行 | 0 | 0 | ✅ |

### B2 是最关键的一条

```
B2 exit=14
[拒绝] 不覆盖已登记的工作目录
       旧目录有 1 个实质文件：...rootA/work/n1（新目标 ...rootB/work/n1）
       要迁移：work-init n1 --rebind --by-user --why "<原因>"

账本 workdir 仍是 rootA  ✓ 未被改动
```

**"照工具提示操作就会覆盖"这个闭环，被堵住了。**

### 无回归（B9）

| 用例 | exit | 期望 |
|---|---:|---:|
| A1 毒节点 `--strict` | 12 | 12 ✅ |
| A7 `ssc --strict` | 12 | 12 ✅ |
| A6 `qss --strict` | 0 | 0 ✅ |
| A9 `qss` 无参数 | 0 | 0 ✅ |

**P0-A 的行为一点没变。**

---

## 四、四个自检全绿

`check_structure` / `check_quality` / `check_pluggable` / `check_refs` 全部 exit=0。

**真 `state.json` 未被碰**：mtime 仍是 18:55、34702 字节。

---

## 五、我自己发现并修的一个缺陷

**B4 第一次跑通时，`rebind_log` 是 `None`。**

我在方案里承诺"记入 rebind_log"，代码里漏了。
**补上后重测，记录正确**：

```json
[{"at": "2026-12-15 00:58:40",
  "from": "E:/gone/work/n1",
  "to": "...rootB/work/n1",
  "by": "user",
  "why": "整盘迁移 E:→Temp"}]
```

**这个漏掉说明**：方案里写了不等于代码里做了。**必须逐条对着方案验。**

---

## 六、两个反例的处置（回应甲和乙）

| 反例 | 谁提的 | 处置 |
|---|---|---|
| 移动硬盘没插 → `is_dir()` False → 静默改写 | 甲 | **状态 5（lost）拒绝 exit 15**，提示"插上后重跑" |
| 整盘迁移、旧目录已删 → 永久阻塞 | 乙 | **`--rebind --by-user --why` + 目标须有 `.acas-node.json`** |

**乙那条的关键是第三项**：`--by-user` 保证是人做的决定，
`--why` 保证留痕，**标记文件保证"这个目录真是这个节点的"**。

**没有标记文件 → 拒绝**（B5）。这样不能随便指向一个目录就把账本改走。

---

## 七、仍未做（明确边界）

| 项 | 为什么没做 |
|---|---|
| `contract-active`（1897 行）的 workdir 写入 | 它前面有 `BRIEF.md` 存在性检查兜着，风险较低。本轮做范围控制 |
| `contract-draft` / `contract-import` 的 `ensure_workdir` | 它们建目录但不改账本，不造成"账本指向错处" |
| `.acas-node.json` 的版本迁移 | 现在是 v3 固定值，没有迁移逻辑 |

---

## 八、回滚方式

```bash
cd H:/agent/ACAS
cp discussion/2026-12-14-frontier-models/50-实施轮/30-补丁/orchestrate.py.pre-p0b-* \
   01-core/scripts/orchestrate.py
git checkout -- 01-core/features/ref-commands/FEATURE.md
```
