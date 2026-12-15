# 命令与退出码全表

> **所属**：acas-core · 契约内核
> **总管**：见 `../../SKILL.md`

# 命令速查（40 个）

> 从 SKILL.md 拆出（正文超过 800 行硬上限）。
> 只列**什么时候会用到**。完整参数用 `<命令> --help`。

> 只列**你什么时候会用到**。完整参数用 `<命令> --help`。

### 开工 / 契约

| 命令 | 何时用 |
|---|---|
| `doctor [--port N]` | 开工前体检（Python、git、状态文件、桥接端口）|
| `work-init <节点>` | 建六个固定子目录 |
| `contract-draft <节点> ...` | 执行方起草契约 |
| `contract-import <文件>` | 从已有契约文件导入（不重写）|
| `contract-review <节点>` | 机器筛形式（P0/P1 拦路）|
| `contract-reject <节点> --why "P0: ...\|P1: ..."` | **驳回（正常流转，exit=0）** |
| `contract-active <节点> --by-user\|--by-agent X --mode auto\|checkpoint\|manual` | 批准 + 定档位 |
| `contract-show <节点>` | 看契约全文 |
| `contract-extend <节点> --add P --why W` | 同一轮内增补路径（只增不删）|

### 干活

| 命令 | 何时用 |
|---|---|
| `workspace <节点> --repo R [--allow-dirty]` | **动手前开独立 worktree** |
| `workspace-check <节点>` | 过闸：越界检查（exit=8）|
| `workspace-drop <节点> --force` | 丢弃整个工作区（改动全消失）|
| `claim <节点> --text T --verify CMD --expect S` | **每条结论都要举证** |
| `claims <节点>` | 看台账（有据几条 / 无据几条）|
| `skip <节点> --item I --reason R --why W` | 做不了的跳过留档 |
| `skips <节点>` / `unskip <节点> --item I` | 看跳过清单 / 标为已处理 |
| `budget <节点>` | 看预算（`claim`/`receipt` 自动记账）|

### 收活 / 验收

| 命令 | 何时用 |
|---|---|
| `receipt-schema` | 打印回收单模板 |
| `receipt <节点> --file F` | 收结构化回收单（缺字段拒收）|
| `receipts <节点>` | 看历史回收单 |
| `work-check <节点> --strict` | 收工前查六目录 + 台账 |
| `checkpoint <节点> --label L` | 拍可回滚快照 |
| `checkpoints <节点>` / `rollback <节点> --to L --force` | 列快照 / 回滚元数据 |

### 提案（状态三层）

| 命令 | 何时用 |
|---|---|
| `layers <节点>` | 看三层：正式 / 证据 / 提案 |
| `propose <节点> --add P --why W [--auto-adopt]` | 执行方提提案（不直接改正式）|
| `adopt <节点> --id P1` | 采纳提案 |

### 档位 / 派单

| 命令 | 何时用 |
|---|---|
| `mode <节点> [--set auto\|checkpoint\|manual --why W]` | 看/改自主档位 |
| `dispatch-note <节点> [--write F]` | **按契约内容自动生成派单里的工具用法** |
| `should-split --baseline B --dependency Y/N --overlap Y/N` | 该不该 fan-out（**编码任务通常不该**）|

### 信任分

| 命令 | 何时用 |
|---|---|
| `trust-tables` | 看惩罚表 / 加分表全表 |
| `trust [名字] [--limit N]` | 查某人分数与历史 |
| `trust-penalize <名字> --code C --note N` | 扣分（写错 code 会列出全部可用代码）|
| `trust-reward <名字> --code C --note N` | 加分（**必须独立 agent 复核**）|
| `strictness` | 看条款三档定义 |

### 运维

| 命令 | 何时用 |
|---|---|
| `backup` | **清理前必跑**（备份 state/trust）|
| `clean [--junk P]` | 只清缓存，**绝不碰台账** |
| `reset --yes-i-know` | 清空台账（危险）|
| `review-paths <repo> --expect P` | 越界检查（被 `workspace-check` 覆盖，保留兼容）|

---

## 独立脚本（**不是 orchestrate.py 的子命令**）

> ⚠️ 下面这些是**单独的文件**，不通过 `orchestrate.py <子命令>` 调用。
> 写进这一节是为了不让人误以为 `orchestrate.py diagnose` 能跑。

| 脚本 | 位置 | 何时用 |
|---|---|---|
| `diagnose.py facts <日志>` | `05-metrics/scripts/` | **把会话日志变成事实表**（每轮次数/文件/时长）+ 检出重复动作 |
| `diagnose.py probe` | 同上 | 探测本机有哪些会话日志 |
| `alpha_omega.py score` | `05-metrics/scripts/` | 算 `score(G)` 五信号（数据不足会 `exit=4` 拒绝）|
| `alpha_omega.py rules` | 同上 | 列可优化规则 + 三条防自欺约束 |
| **`recycle.py <路径>...`** | **`01-core/scripts/`** | **把文件/目录送进回收站（可还原）** |
| `check_structure.py` | 仓库根 | 结构五查（包/总管/功能/manifest/路由表）|
| `check_pluggable.py` | 仓库根 | 可插拔四查（core 无外依赖 / 自包含 / 缺降级 / 行数上限）|

### `recycle.py` —— 删除但可还原

```bash
python 01-core/scripts/recycle.py <文件或目录> [...]
```

| 退出码 | 含义 |
|---|---|
| 0 | 已送回收站 |
| 2 | 没给参数 |
| 3 | **路径不存在** |
| 5 | SHFileOperationW 返回非 0 / 被中止 |

**为什么需要它**（2026-12-09 实测，三条路都被堵）：

| 方案 | 结果 |
|---|---|
| `Add-Type` + `Microsoft.VisualBasic.FileIO.FileSystem` | ❌ 安全策略拦：`Add-Type compiles and loads .NET code at runtime` |
| `Shell.Application` COM（`$item.InvokeVerb("delete")`）| ❌ 安全策略拦：`COM object instantiation can run arbitrary code` |
| `os.remove` / `Path.unlink` | ⚠️ 不拦，但**不可还原** |
| **`ctypes` + `SHFileOperationW`** | ✅ **既不编译代码也不实例化 COM** |

**关键参数**：`FOF_ALLOWUNDO = 0x40` 才有「可还原」；
`pFrom` 必须是**双 `\0` 结尾**的多字符串（Win32 老约定，漏了会只删第一个）。

### `diagnose.py facts` 用法

```bash
python 05-metrics/scripts/diagnose.py facts <日志> [--json] [--out F] [--format dsh|workbuddy]
```

| 支持格式 | 轮次怎么切 |
|---|---|
| **DSH**（`~/.dsh/sessions/**/session.v4.jsonl.zstd`）| `data.turn` |
| **WorkBuddy**（`~/.workbuddy/projects/**/*.jsonl`）| `providerData.startsNewUserRequest` |

**退出码**（与主表口径一致）：

| 码 | 含义 |
|---|---|
| 0 | 成功 |
| 4 | 文件不存在 / 空文件 / zstd 解压失败 |
| 5 | **无法识别格式**（既无 `data.turn` 也无 `timestamp`）|

**输出什么**：整体（事件数/轮次/时间范围）+ 逐轮（assistant/tool 次数、文件数、时长）
+ 每轮工具分布 + 每轮文件清单 + **重复动作**（同签名 >3 次 / 模式重复≥2，窗口 20 步）。

**不输出什么**：任何「空转 / 有病 / 建议」类判断。见 `ref-gotchas` 第 4 条。

### ⚠️ DSH 的 prompt 只有前 50 字能读到（2026-12-09 实测）

**想从日志里读「派单原文」的人必须知道这条**，否则会以为任务没有派单。

| 来源 | 内容 | 长度 |
|---|---|---:|
| `session_projcache/sessions/<id>.json` 的 `turnOutline.turns[].prompt` | **只有前 50 字符**（截断）| 固定 ~50 |
| 事件流里的 `user/message` | 长派单的文本**为空** | 0 |
| `system/message` | 项目指令全文 | 可达 **113,969** |
| `user/message`（system-reminder 类）| | 可达 **21,125** |

**实测（会话 `dd5f3271`，22 轮）**：`turnOutline.prompt` 每轮都不超过 50 字符，
turn 15/16/17 的身份块派单**只能看到开头**

```
task-1 lane-7c4a91e2 === 零、你的身份（先读这段，再读任务）=== 你是执…
```

**后面写了什么，从日志里读不出来。**

### 正确做法：派单原文单独落盘

**不要指望事后从 DSH 日志里还原派单全文。** 派单时就把原文存文件：

```
<节点>/_dispatch/rN-tasks.txt      ← 派单原文（权威副本）
<节点>/_watch/rN-full.txt          ← 回复全文
<节点>/04-归档/rN-审核.md           ← 审核结论
```

**这也是项目规则 §5.2「收工时交什么」的由来** —— 那三件套不是形式主义，
**是因为日志本身不保存这些全文。**

### 能读到什么（用于事后核对）

| 想核对 | 从日志能不能读 |
|---|---|
| 一共几轮 / 每轮多久 / 调了几次工具 | ✅ `turnOutline` + 事件流 |
| 每轮**开头 50 字**的提问 | ✅ |
| **派单全文（含身份块之后的内容）** | ❌ **读不到** |
| 执行方说了什么（`assistant/message`）| ✅ 有全文 |
| 执行方调工具时传的参数（`tool/call.arguments`）| ✅ 有全文 |
| 有没有重复动作 | ✅ `diagnose` 现成能力 |

**结论**：**「执行方做了什么」读得到；「我们要求它做什么」读不到全文。**
所以**派单必须自己留档**，这是唯一可靠的办法。

---

## 退出码全表

| 码 | 含义 | 调用方该怎么做 |
|---|---|---|
| 0 | 成功（**含驳回成功**） | 继续 |
| 2 | **参数错**（值不合法 / 为空 / 路径不是有效目录） | 改参数重跑 |
| 3 | **对象不存在**（节点 / 契约文件 / 工作区 / 不是 git 仓库） | 先建再跑 |
| 4 | **状态或数据不对**（非法迁移 / 不是合法 JSON / 前置条件未满足） | 查状态，别硬推 |
| 5 | **形式不合规**（缺字段 / 证据不足 / 基线脏 / 缺备份） | 补齐再跑，**不算失败** |
| 6 | **越权或冲突**（不给批准人 / 工作区已存在 / 后门命令） | 换方式 |
| 7 | **数量对不上**（结论说 N 处但输出不是 N 行） | 改结论或收紧命令 |
| 8 | **越界 / 真不可逆** | **停**，人看 |
| 9 | **缺必填的理由类字段**（`--why` / `--risk` / `--revert`） | 补上再跑 |
| 12 | **阶段与契约状态不符**（交付验收但契约不是 active） | 送审用 `--phase draft_review`；收工前先 `contract-active` |
| 13 | **零有据结论**（交付验收时结论台账 0 条有据） | 至少登记 1 条 `claim … --verify … --expect …` |
| 14 | **不覆盖已登记工作目录**（旧目录有实质文件且新位置不同）／**需确认补登记**（目录已有内容但账本无 workdir） | 迁移用 `--rebind --by-user --why`；就地补登记用 `--adopt` |
| 15 | **登记的工作目录已失联**（账本有登记但目录不存在） | 插上磁盘重跑；确已搬迁用 `--rebind --by-user --why`（目标有 `.acas-node.json` 则直接过，新目录无标记需再加 `--adopt`） |

⚠️ **2/3/4 有重叠**：判据是「**错在输入还是错在状态**」
- 输入给了但值不对 → **2**
- 输入指向的东西不存在 → **3**
- 东西在，但它的状态不允许这个操作 → **4**

**三个最容易被误判的**：

| 场景 | 实际码 | 别误判成 |
|---|---|---|
| `contract-review` 筛出 P0/P1 | **5** | "失败" —— 这是**一次正常驳回**，接着 `contract-reject` |
| `contract-reject` 成功 | **0** | "失败了" —— 驳回成功就是成功 |
| 主仓库基线脏不让开 worktree | **5** | "越界" —— 是前置条件没满足，加 `--allow-dirty` 可放行 |

---

## 边界：这份命令表什么时候**不该信**

### 一、它只保证"命令存在"，不保证"参数对"

**这是最大的边界**。本表列的是子命令，**参数名、取值集合、互斥关系都没列**。

```bash
# ✓ 本表能告诉你的
orchestrate.py skip 存在

# ✗ 本表不能告诉你的
skip --reason 只接受 {no-evidence, blocked, out-of-scope}
     （写错会被 argparse 拒，exit=2）
```

**唯一可靠的做法**：写进派单/脚本前跑一次 `--help`。
`check_refs.py` 的「命令名核查」也只核子命令名，**不核参数**（它的 docstring 里已注明）。

### 二、退出码的"含义"依赖上下文

同一个码在不同命令下意思不同：

| 码 | `contract-review` | `contract-active` | `dispatch-note` |
|---:|---|---|---|
| **5** | 有拦路问题（正常驳回） | 缺 `--why/--risk/--revert` | 缺 BRIEF / BRIEF 还是模板 |
| **6** | —— | 自批超限 / 后门 | 契约未 active、下一手归人 |
| **9** | —— | 自批三样没写全 | 预算超限 |

**所以：判"是不是失败"不能只看码，要看是哪个命令 + 哪一行提示。**
`dispatch-note` 的 `exit=6` 有时是"该派了"的反面（推不动），
有时是"还没批准" —— **两者都该停，但下一步动作完全不同**。

### 三、这份表本身会过期

**2026-12-15 实测**：本表原有 `node-contract-draft` / `node-contract-review` / `node-init`，
**三个都已经不存在了**（`node-init` 是后门，已移除；另两个改名为 `contract-*`）。

**判据**：**报错 `invalid choice` 就是表过期了，不是命令写错**。
先用 `--help` 拿当前清单，再来对。

---

## 代价（必须承认）

- **维护成本随命令数线性增长** —— 现在是 **47 个子命令**（2026-12-15 实测），
  加一个就得改本表 + `check_refs.py` 的自测用例
- **"命令名核查"有 3 处语境例外**（见 `check_refs.py` docstring）——
  它在警告/提议/演示报错时不报，**所以真漏了也可能被跳过**
- **本表列不全所有用法** —— 每个子命令的完整参数要 `--help`，
  这里只给"有哪些、干什么、什么时候用"

> ⚠️ **写这一节时我刚犯了一次同样的错**：先写了「43 个子命令」，
> 那是从上一轮的会话记忆里抄的。**实测是 47。**
> 这正好印证上面第三条：**命令数这种数字，当天不量就是过期的。**

