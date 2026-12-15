# 评估：`claim` 该不该加契约闸门

> **状态**：评估完成，**未实施**
> **日期**：2026-12-15
> **来源**：`ref-gotchas` §9.5「顺带发现的真漏洞（另案）」——
> 原文写着「要不要修、怎么修，**单独评估**。不在修别的问题时顺带改。」
> **本文就是那次"单独评估"。**

---

## 一、漏洞是什么（原文复述）

```
claim 没有契约闸门 —— draft 状态下 exit=0，claim 照样写进 state。

后果：「没批契约也能留痕迹」。痕迹有了，但证明的是「干了活」，
不是「按批过的契约干了活」——这恰好违背 ACAS 的命题。
```

---

## 二、2026-12-15 实测复核（漏洞仍在）

**不引用旧结论，重新测一遍。**

### 2.1 静态：`cmd_claim` 里没有任何状态前置检查

```
cmd_claim 函数 L435-L767（333 行）
往里查关键词：
  contract   0 处
  契约        0 处
  active     2 处 —— 但两处都**不是**闸门：
               L634 是注释（记录一个已修的 workdir 双层 bug）
               L549 是局部变量 claims，不是契约状态
```

函数里确实有 **10 处 `return die(...)`**，但逐个看全是**内容/取证类**：

| 行 | 退出码 | 拦的是什么 |
|---:|---:|---|
| L450 | 2 | 结论太短（<6 字）|
| L482 / L517 | 2 | 事实性断言缺 `--verify` / 格式不对 |
| L532 / L540 | 3 / 4 | 节点不存在 / 参数冲突 |
| L561 | 9 | `--expect` 没匹配上 |
| L573 | 10 | 命令超时 |
| L588 / L594 | 5 / 6 | 证据无法落盘 / 重复结论 |
| L710 | 7 | 同一命令反复跑（熔断）|

**没有一条查「契约是不是 active」。**

### 2.2 动态：draft 状态下 claim 真的成功

```
contract-draft CG-1  → exit=0，状态 draft
claim CG-1 --text "..." --verify "echo gate-test" --expect "gate-test"
  → exit=0
  → 输出「OK  已登记并验证通过」
  → claims 数组真的多了一条
```

**漏洞确认存在，不是过期结论。**

---

## 三、加闸门会不会破坏正常用法（这是关键）

**如果加完一堆东西跑不动，那还不如不加。**

| 检查 | 结果 |
|---|---|
| **active 后正常 claim** | ✅ `exit=0`，正常放行 |
| **现有测试脚本依赖 draft 下 claim** | **0 个**（`test_*.py` 里没有直接调 claim 的）|

**结论：加闸门是安全的，不会误拦任何现有用法。**

---

## 四、但这里有一个真实的设计冲突（必须说清）

**不能简单地"draft 一律拒"。** 因为有一个正当场景：

### 冲突场景：`contract-import` 反推 BRIEF 时需要 claim 吗

**不需要。** `contract-import` 是"导入既有契约"，它不走 claim。
**查过了，没有这个依赖。**

### 更真实的冲突：**自批之前**想先留一条证据

这个场景**存在但站不住**：

- 如果契约还没批，那你**凭什么**开始干活？
- 如果已经开始干活了，说明契约该批而没批 —— **那要修的是"为什么没批"，不是"允许无契约留证"**

**所以：不加"draft 例外"是更正确的选择。**

> **但要留一个明确的后门**：`--no-contract-gate` 之类的显式开关，
> 让"我知道自己在干什么"的情况能过去，并且**留痕**。
> 理由：ACAS 的一贯原则是「**有边界 + 有留痕 + 有后果**」，
> 而不是"一律禁止"（见 `auth-trust-score` §10.5.1 那次修订的教训）。

---

## 五、建议的修法（未实施，供执行方参考）

```python
# 位置：cmd_claim 开头，取到节点 n 之后、处理 text 之前
cur = n.get("state") or "draft"
if cur != "active" and not getattr(a, "no_contract_gate", False):
    return die(6, f"[拒绝] 契约还没批准（当前 {cur}），不能登记证据。",
               f"       证据的意义是「按批过的契约干了活」；",
               f"       没批就登记，证明的只是「干了活」。",
               f"       要推进：orchestrate.py contract-active {a.node} --by-user",
               f"       确需先留证（我知道自己在干什么）：加 --no-contract-gate")
```

**配套三件（缺一件就不算修完）**：

| # | 要做什么 | 为什么 |
|---|---|---|
| 1 | `--no-contract-gate` 必须**写进 claims 记录** | 留痕。事后能查"这条证据是绕闸门进来的" |
| 2 | `ref-commands` 的退出码表**补上 `claim → 6`** | 否则下次又被误判成"别的 6" |
| 3 | 这一页（或 `ref-gotchas` §9.5）**改成"已修 + 版本号"** | 否则就是它自己批评的「旧结论留存」|

---

## 六、验收口径（如果要修）

```bash
# ① draft 下 claim 必须 exit=6，且理由含「契约」二字
orchestrate.py claim <draft节点> --text "..." --verify "echo x" --expect "x"
#   期望 exit=6，stderr 含「契约」「批准」之一
#   ⚠️ 只判 exit!=0 不算数 —— 见 ref-gotchas §9.4 那次连错三次的教训

# ② active 下 claim 必须 exit=0（不能误拦）
#   期望 exit=0

# ③ 绕闸门要留痕
orchestrate.py claim <draft节点> --no-contract-gate --text "..." ...
orchestrate.py claims <节点> | grep -c "no_contract_gate"
#   期望 ≥1

# ④ 回归：32 个功能全绿 + 五项检查 exit=0
```

**判据要点（从 `ref-gotchas` §9.4 抄）**：

```python
# ✓ 对：连拒绝理由一起核
def is_the_gate_i_am_testing(stderr):
    return any(kw in stderr for kw in ("契约", "active", "批准", "未生效"))

blocked = (r.returncode != 0) and is_the_gate_i_am_testing(r.stderr)
```

**只判 `exit != 0` 会把"别的原因失败"当成"闸门生效"** —— 这个坑已经踩过三次。

---

## 七、为什么这篇评估没有直接改成代码

按分工（`01-dsh-交叉评估.md` §0）：

> **要动手改仓库/跑构建/做验证 → 派给执行方。**
> 我最多写方案和验收口径。

**本文是「方案 + 验收口径」，不是「改好的代码」。**
修不修、什么时候修，由用户决定。
