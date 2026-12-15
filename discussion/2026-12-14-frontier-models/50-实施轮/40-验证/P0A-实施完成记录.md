# P0-A 实施完成记录

> 2026-12-15 00:35
> **实施者：主持人（接管甲未完成的部分）**
> 起因：甲做到第 1 处编辑后陷入上下文压缩循环（906 事件、103K 输出 token、compaction 连续触发两次）

---

## 一、谁做了什么

| 部分 | 谁做的 | 证据 |
|---|---|---|
| 方案设计 | **甲（claude-opus-5.5）** | `20-方案/甲-实施方案.md` |
| 第 1 处编辑（`_real_in` / `_phase_of` / 常量） | **甲** | git diff 前 42 行 |
| 其余 6 处编辑 + 3 份文档同步 | **主持人** | git diff 后 65 行 |
| 方案对抗审查 | **乙（gpt-6.3-astra）** | 进行中 |

**甲的设计被完整采纳，一行没改。** 它只是没跑完就被上下文限制卡住了。

---

## 二、改了什么（7 处代码 + 3 份文档）

### 代码（`01-core/scripts/orchestrate.py`，+107 / -19）

| # | 改动 | 谁 |
|---|---|---|
| 1 | 新增 `NO_SKIP_DEFAULT`、`_real_in()`、`_phase_of()` | 甲 |
| 2 | `cmd_work_check` 开头加载 state + 算 `no_skip` | 甲 |
| 3 | 目录循环改用 `_real_in()`；`skip and name in no_skip` → 计入 `empty` | 主持人 |
| 4 | 状态闸门：`delivery_acceptance` 且非 active → **exit 12** | 主持人 |
| 5 | `draft_review` 分支：材料齐 → exit 0 | 主持人 |
| 6 | 零断言闸门：交付验收 0 条有据 → **exit 13** | 主持人 |
| 7 | 删掉重复的 `jload`（甲加在头部，原 1212 行还有一处） | 主持人 |
| 8 | `contract-draft --skip-ok` 校验 + 落盘 | 主持人 |
| 9 | `CONTRACT.md` 镜像显示 `skip_ok` | 主持人 |
| 10 | `contract-show` 显示 `skip_ok` | 主持人 |
| 11 | 注册 `--phase`、`--skip-ok` 参数 | 主持人 |

### 文档（3 份）

| 文件 | 改什么 |
|---|---|
| `01-core/features/ref-commands/FEATURE.md` | 退出码表加 11/12/13 |
| `02-proof/features/proof-three-checks/FEATURE.md` | 「12-07 实测 exit=0」加日期标注，说明是旧语义 |
| `QUICKSTART.md` | 加 `--phase draft_review` 用法 |

---

## 三、验证结果（全部实跑，不接管道）

### 六个用例，零偏差

| 用例 | 场景 | exit | 期望 | 结果 |
|---|---|---:|---:|---|
| **A1** | 毒节点（六目录全 SKIP、不在账本）`--strict` | **12** | 12 | ✅ |
| **A7** | `system-status-cards`（review）`--strict` | **12** | 12 | ✅ |
| **A6** | `qss-cctabs-style`（active、4 条 claim）`--strict` | **0** | 0 | ✅ 无误伤 |
| **A5** | `system-status-cards --phase draft_review` | **0** | 0 | ✅ |
| **A9** | `qss` 不带参数（旧行为） | **0** | 0 | ✅ 向后兼容 |
| **A10** | `system-status-cards` 不带参数（旧行为） | **0** | 0 | ✅ 向后兼容 |

**A9/A10 特别重要**：不带任何参数时行为完全不变，**旧用法不受影响**。

### A8：验证验证器（甲的设计，本记录最关键的一条）

**A8a**：在临时副本里把 `return 12` 改成 `pass`

| 版本 | exit | 说明 |
|---|---:|---|
| 原版 | **12** | 状态闸门拦住 |
| 关掉 12 | **4** | 被缺项闸门接住 |

**证明 12 确实来自「状态不是 active」，不是别的巧合。**

**A8b**：再关掉 `no-skip` 和 `return 13`

| 版本 | exit |
|---|---:|
| 三道闸门全关 | **0** |

**完整链条**：12 →（关12）→ 4 →（关no-skip+13）→ 0

**这证明三道闸门逐层生效，每一道都必要。**

### 四个自检脚本

| 脚本 | exit |
|---|---:|
| `check_structure.py` | 0 |
| `check_quality.py` | 0 |
| `check_pluggable.py` | 0 |
| `check_refs.py` | 0（238 处引用零问题） |

### 真 `state.json` 未被碰

```
mtime: 2026-12-14 18:55:32   （仍是 18:55，没变）
size:  34702 字节
```

**所有毒用例都在临时副本里跑。**

---

## 四、我踩的两个坑（都在同一轮里）

### 坑 1：接管道拿到的是管道的退出码

```bash
$ python orchestrate.py work-check poison-node --strict 2>&1 | tail -5
exit=0            ← 这是 tail 的退出码，不是 python 的
```

**不接管道才对：**

```bash
$ python orchestrate.py work-check poison-node --strict > /tmp/o.txt 2>&1
exit=12           ← 正确
```

**这个坑 C 在 R1 就提醒过**（「如果你把命令接进管道，拿到的是管道的退出码」），我还是踩了。

### 坑 2：`/tmp` 在 Windows 上不可靠

```bash
$ python -c "open('/tmp/acas-a8/orchestrate.py')"
FileNotFoundError: '\tmp\acas-a8\orchestrate.py'
```

**改用 `C:/Users/zhang/AppData/Local/Temp/` 才行。**

**而且第一次 A8a 因此跑了原文件，得到 exit=12 假装"验证通过"**——
如果我不检查文件是否真复制了，就会把"没验证"当成"验证通过"。

### 坑 3：我的产物又一次污染了 `check_refs`

改完第一次跑，`check_refs` **exit=7**，3 处都在我的实施记录里：

```
第一处改动-实施记录.md 第 194 / 201 / 202 行，各有一处命令名误报
```

**我在「描述我之前误报了什么」的时候，又制造了新的误报。**

改写措辞后 exit=0。

---

## 五、仍未做的（P0-B）

| 项 | 状态 |
|---|---|
| `work-init` 绑定保护 | **未做** |
| `WORKDIR_MARK` 节点身份标记 | 未做 |
| 「已绑定但失联」区分 | 未做（设计已定，见 `对乙方案的三点答复.md` D2） |
| `contract-active` 的 workdir 写入 | 未改 |

**为什么没做**：
1. P0-A 已经消耗大量验证精力，先确认它稳
2. P0-B 涉及 `ensure_workdir`，会连带影响 `work-init` 的建目录行为，风险更大
3. **乙的审核报告还没回来**，我想先听它的意见

---

## 六、回滚方式

```bash
cd H:/agent/ACAS
git checkout -- 01-core/scripts/orchestrate.py \
                01-core/features/ref-commands/FEATURE.md \
                02-proof/features/proof-three-checks/FEATURE.md \
                QUICKSTART.md
```

**备份另有一份在 `30-补丁/*.pre*`。**

---

## 七、甲这一轮的贡献（必须记）

**它的方案质量很高，我一行没改就实施了：**

1. `_real_in()` 提取成共用函数，明确写「work-check 与 work-init 共用这一份判据，不许各写一份」
   —— 直接针对"同一语义多份实现"的病根
2. 状态闸门放在缺项判定**之前**的处理顺序 —— 它自己发现的，理由是"否则会掩盖更根本的问题"
3. A8 拆成 A8a/A8b —— 因为它发现"只关一道闸门时会被下一道接住"
4. `skip_ok` 用独立字段而不是塞进 `clauses.strict` 的自然语言 —— 避开乙方案里的解析风险
5. **主动拒绝在我改过的脏基线上工作**

**它只是被上下文限制卡住了，不是能力问题。**
