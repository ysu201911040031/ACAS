# 资料库清单（refs）

> **本文件进 git，跟着 ACAS 仓库走。**
> 目的：换机器 / 新会话 / 别人接手时，**一个文件就能知道有哪些参考材料、从哪来、怎么重建**。
>
> 最后更新：2026-12-11
> 维护方式：**手工**（ACAS 暂无 `refs` 命令，见文末「待办」）

---

## 使用约定（先读这 5 条）

| # | 约定 |
|---:|---|
| 1 | **`refs/` 不进 git**（体积大、且多为第三方原文）。本清单进 git。 |
| 2 | 路径一律写**相对 ACAS 仓库根**的形式：`refs/<名字>/`。**不写 `H:\...`** |
| 3 | 每条必带：**来源 URL + 许可 + 文件数 + 重建命令**。缺一条就不算登记完。 |
| 4 | 「验证等级」沿用资料库口径：**A** 本地有原文 / **B** 抓过全文无本地副本 / **C** 只读二手 / **D** 仅确认存在 |
| 5 | 未读内容的一律标 D，**不能当依据引用** |

---

## 一、已入库（本地有原文，A 级）

> **实测合计：`refs/` 1277 个真实文件 / 35 MB**
> （不含 `.git` 内 29 个；两个仓库各带自己的 `.git`）
> 测于 2026-12-11 21:50，命令：`Get-ChildItem refs -Recurse -File | ? { $_.FullName -notlike "*\.git\*" }`

### 1.1 `refs/vibe-coding-cn/` — 道法术器四层 + α/Ω 原始定义

| 项 | 值 |
|---|---|
| 来源 | https://github.com/2025Emma/vibe-coding-cn |
| 许可 | MIT |
| 规模 | **634 文件 / 29 MB**（原始 846，2026-12-09~10 三轮清理删 183；634 ≈ 817−183）|
| 关键内容 | `i18n/zh/prompts/coding_prompts/`（43 篇）、`libs/external/prompts-library/`（97 分类）|
| 重建 | `git clone --depth 1 https://github.com/2025Emma/vibe-coding-cn refs/vibe-coding-cn` |
| 清理记录 | `ACAS资料库/06-refs评估/C4-清理总账.md`（**不进 git**，在本机资料库）|
| 备注 | ⚠️ 清了 183 个文件，**重克隆会全部回来**。清理清单不在本仓库里。 |

### 1.2 `refs/cursor-pstack/` — Lauren Tan 的 pstack（60 skill）

| 项 | 值 |
|---|---|
| 来源 | https://github.com/cursor/plugins （**子目录 `pstack/`**）|
| 许可 | MIT © 2026 Lauren Tan |
| 版本 | plugin.json `v0.15.51` |
| 规模 | **643 文件 / 6.5 MB**（sparse checkout，只拉 `pstack/`）|
| 关键内容 | 60 个 skill：`create-verification-skill` / `maintain-verification-skill` / 23 个 `principle-*` / `unslop` / `tdd` |
| 重建 | 见下方命令（**必须 sparse，否则会拉整个 cursor/plugins**）|

```bash
cd refs
mkdir cursor-pstack && cd cursor-pstack
git init -q
git remote add origin https://github.com/cursor/plugins.git
git config core.sparseCheckout true
echo "pstack/*" > .git/info/sparse-checkout
git fetch --depth 1 origin main
git checkout main
```

---

## 二、待入库（只读了元数据，D 级，**未读内容**）

> 下面这些**不能当依据引用**。要引用必须先克隆 + 读。

| # | 仓库 | ★ | 为什么记它 | 优先级 |
|---:|---|---:|---|---|
| 1 | [poteto/verification-skill-example](https://github.com/poteto/verification-skill-example) | 288 | **pstack 验证 skill 的最小可读样例**（project-local verification skill + large-app feature map）| **高** |
| 2 | [poteto/brainmaxxing](https://github.com/poteto/brainmaxxing) | 485 | `persistent memory and skill improvement` —— 与「教训固化成结构」同域 | 中 |
| 3 | [poteto/noodle](https://github.com/poteto/noodle) | 921 | `Orchestrate agents using skills`（Go）—— 与 04-dispatch 同域 | 中 |
| 4 | [poteto/how](https://github.com/poteto/how) | 1,097 | `skill for explaining architecture` | 低（pstack 里有同名 skill）|
| 5 | [obra/superpowers](https://github.com/obra/superpowers) | — | 「Evidence over claims」同命题；`verification-before-completion` | 中 |
| 6 | [funny8kids/ai-agent-handbook](https://github.com/funny8kids/ai-agent-handbook) | 1★ | **v3 结构唯一依据**（supervisor-pattern）——星少但质量高 | **高** |

**这条规则要记住**：表里任何一个，**没克隆就不能写进 FEATURE.md 当依据**。

---

## 三、迁移时会发生什么（诚实说明）

### 3.1 能跟着走的

| 项 | 去哪 |
|---|---|
| ACAS 仓库本体（6 包 / 32 功能）| ✅ git |
| 本清单 | ✅ git |
| `state.json` / `trust.json` | ❌ **被 .gitignore 排除**（运行数据）→ 靠 `orchestrate.py backup` |
| `work/`（任务产物）| ❌ **被 .gitignore 排除**（85 MB 含 PNG）→ 需手动拷 |
| `refs/`（参考材料）| ❌ **不进 git**（体积）→ 按本清单第一节**重建** |

### 3.2 不能靠本清单恢复的（必须另有备份）

| 项 | 现状 | 风险 |
|---|---|---|
| `state.json`（3 节点 / 4 claims / 2 receipts）| 只在 `01-core/scripts/`，`.gitignore` 排除 | **盘坏即丢** |
| `trust.json`（75 分 / 扣分史）| 同上 | 同上 |
| `work/calib-flows-refactor`（415 文件）| `.gitignore` 排除 | 同上 |
| `refs/` 的**清理决策**（删了哪 183 个、为什么）| 只在 `ACAS资料库/06-refs评估/` | 重克隆后清理白做 |

**最后一条最容易被忽略**：`refs/` 可以重建，但「**删哪 183 个的决定**」不在仓库里。

---

## 四、维护约定

| 什么时候改这个文件 | 改什么 |
|---|---|
| 新克隆一个仓库到 `refs/` | 加到第一节（含重建命令） |
| 读了一个 D 级仓库并决定用 | 升级到 A 或 B，**写明读了什么** |
| 清理了 `refs/` | 在 1.1 那种「备注」里写清「删了多少、清单在哪」 |
| 换了机器 | 按本文件重建，**别指望自动** |

---

## 五、待办（让这变得可自动）

- [ ] **ACAS 没有 `refs` 命令**（2026-12-11 实测，40+ 个命令里没有）。
      现在这个文件是**手工维护**的 —— 会忘、会过期。
- [ ] 可考虑：`orchestrate.py refs list` 读 `refs/*/\.git/config` 的 remote url，
      自动生成第一、二节。**但先别做** —— 现在只有 2 个仓库，手工够用。
- [ ] 5 个脚本硬编码 `H:\agent\ACAS资料库\...`（`05-metrics/scripts/_*.py`），
      **换机器会断**。这些是历史分析脚本，不是核心链路，暂不改。
