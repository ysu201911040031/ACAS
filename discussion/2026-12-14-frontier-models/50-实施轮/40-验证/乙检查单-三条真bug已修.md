# 乙的检查单发现的 3 个真 bug（已修）

> 乙（gpt-6.3-astra）交了 38,538 字节的检查单，`20-方案/../60-审核/乙-检查单与薄弱点.md`
> 它标了 8 条「失败」，我抽最严重的三条验证 —— **全部成立**。

---

## Bug 1（A8）：`kind=fact` 但 `matched=False` 的记录会蒸发

### 现象

```
输入：1 条 matched fact + 1 条 fact 但 matched=False
输出：有据 1 条｜无据 0 条 → exit 0（放行）
```

**那条未命中的事实断言，既不算"有据"也不算"无据"，从统计里消失。**

### 根因

```python
facts = [c for c in claims if c.get("kind") == "fact" and c.get("matched")]
no_ev = [c for c in claims if c.get("kind") != "fact"]
```

`kind=="fact" and matched==False` 两个条件都不满足 → 两边都不收。

### 修法（三分类）

```python
facts  = [c for c in claims if kind=="fact" and matched]
missed = [c for c in claims if kind=="fact" and not matched]     # ← 新增
no_ev  = [c for c in claims if kind!="fact"]
```

并加拦截：

```python
if missed and phase == "delivery_acceptance":
    print("\n  交付验收：有事实断言未命中 → 不许收工。")
    return 5
```

### 验证

| 版本 | exit |
|---|---:|
| 修前 | **0**（放行）|
| 修后 | **5**（拦下，点名"事实断言未命中 1 条"）|

---

## Bug 2（A10）：送审时 `00-需求`/`01-契约` 可以只放 SKIP

### 现象

```
00-需求/SKIP.md、01-契约/SKIP.md（其余四个目录有实质内容）
→ exit 0，"✓ 送审材料齐全，可以送审"
```

**一个连"要做什么"都没写清的节点，被判可以送审。**

### 根因

`draft_review` 分支只检查 `bad`（缺目录/空目录），
而 SKIP.md 让目录"不空"，所以 `bad` 为空。

### 修法

```python
# 送审的底线：需求与契约必须有实质内容，不能用 SKIP 代替
core_missing = [d for d in ("00-需求", "01-契约") if not _real_in(root / d)]
if core_missing:
    print(f"✗ 送审底线不满足：{', '.join(core_missing)} 没有实质内容"
          f"（SKIP.md 不能代替需求与契约本身）")
    return 4
```

**注意这是无条件底线**——不像 `delivery_acceptance` 的 `no_skip` 可以用 `skip_ok` 豁免。
因为需求与契约本身就是送审的对象。

### 验证

| 版本 | exit |
|---|---:|
| 修前 | **0** |
| 修后 | **4**（点名缺 00-需求、01-契约）|

---

## Bug 3（B4）：短记录被当成"空壳"，允许覆盖

### 现象

旧工作目录里有 `note.txt`（内容"已改 A"，**9 字节**），
在别处跑 `work-init` → **exit 0，允许覆盖**，理由是"旧目录只有模板/空壳"。

### 根因

我用了 `_real_in()` 判"目录有没有被用过"，
而 `_real_in()` 带「去空白后 ≥40 字」的门槛——**那是判"是不是实质交付物"的标准，不是判"目录有没有被人动过"的标准**。

**短记录也是历史，不能因为短就当没有。**

### 修法

新增 `_dir_touched(root)`：六个子目录里**非模板、非 README/SKIP** 的文件，**不论长短**。

```python
def _dir_touched(root: Path) -> list[str]:
    """六个子目录里非模板、非 README/SKIP 的文件（不论长短）。"""
    ...
    if TEMPLATE_MARK in txt: continue
    out.append(str(f))          # ← 不检查长度
```

`_dir_has_real()` 改为 `len(_dir_touched(root))`。

### 验证

| 版本 | exit |
|---|---:|
| 修前 | **0**（允许覆盖）|
| 修后 | **14**（拒绝）|

---

## 修完后完整回归

| 用例 | exit | 期望 |
|---|---:|---:|
| A1 毒节点 `--strict` | 12 | 12 ✅ |
| A6 `qss --strict` | 0 | 0 ✅ |
| A7 `ssc --strict` | 12 | 12 ✅ |
| A9 `qss` 无参数 | 0 | 0 ✅ |
| A5 `ssc --phase draft_review` | 0 | 0 ✅ |
| B2 已绑定有实质、异址 | 14 | 14 ✅ |
| B4 短记录 | 14 | 14 ✅ |

四自检：全部 exit=0。

---

## 乙的检查单里还有 5 条我没验的「失败」

| # | 内容 | 我为什么没验 |
|---|---|---|
| **A2** | 同输入红绿对照（需磁盘级证据） | 需要保留旧版脚本做对照，工作量较大 |
| **A14** | 裸命令不冒充验收（`work-check` 无参数仍说"可以收工"） | 这是**已知设计**（向后兼容），但乙认为文案该改 |
| **A15** | 去标记模板 / 拷贝需求不算产出 | 需要更复杂的伪造检测，超出 P0 范围 |
| **B5** | 仅有嵌套证据（`03-记录/evidence/001.txt`） | `_dir_touched` 已覆盖（会扫到），但要验证 |
| **B6** | pending 不得当未登记 | 需要改 `_cmd_work_init` 的入口传参 |

**乙这份检查单的价值在于**：它把"我以为测过了"变成"逐条列出没测的"。

**它的 38K 里，最有用的不是"已过"的 10 条，是"失败"的 8 条。**
