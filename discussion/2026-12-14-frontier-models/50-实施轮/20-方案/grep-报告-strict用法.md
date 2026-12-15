# grep 报告：`--strict` 的实际用法（甲要求的那一项）

> 2026-12-15 01:05
> 甲在方案风险 1 里说：「我没有 grep 过有没有这种调用。改之前我先 grep 一遍报给你。」
> 这一份就是我跑的 grep 结果。

---

## 结论

**没有任何脚本或自动化调用 `work-check`。所有使用都是人类手动执行。**

**所以 `--strict` 的语义变更不会打破任何自动化。**

---

## 证据

### 1. 脚本/自动化调用：**零**

```bash
$ grep -rn "work-check" --include=*.py --include=*.sh --include=*.bat --include=*.cmd . \
    | grep -v "orchestrate.py" | grep -v "^./discussion/"
（空输出）
```

全仓没有任何 `.py` / `.sh` / `.bat` / `.cmd` 调用 `work-check`。
`orchestrate.py` 自己里只有定义和帮助文本，没有自调用。

### 2. 文档里教的用法：7 处，全是"收工前手动查"

```
QUICKSTART.md:38          $PY $S work-check my-task --strict   # 收工前查
QUICKSTART.md:178         $PY $S work-check <node> --strict    # 查目录 + 查举证
ref-commands:47           work-check <节点> --strict ｜ 收工前查六目录 + 台账
ref-changelog:165         work-check --strict 返回 0 只证明「没有未举证的结论」
proof-three-checks:48     work-check <节点> exit=0（六项齐全或已写 SKIP.md 理由）
proof-three-checks:62     真实节点上 work-check --strict exit=0
proof-three-checks:98     work-check 真实存在且 --strict 可用
research-concepts:176     有未举证的结论 → exit=5 不许收工
```

**全部是"人对节点手动跑"，没有"某脚本解析退出码然后继续"的模式。**

### 3. 有一处引用是"在 draft 节点上用 --strict"吗？

**查不到这种用法。** 文档里所有 `--strict` 的例子都是"收工前"，
而"收工"隐含"活干完了"，活干完的节点契约应该已经 active。

**但有个真实反例**：我自己在 23:47 对 `system-status-cards`（review 状态）
跑了 `work-check --strict`，用来验证我的改动。

**这说明：技术人员会为了"看看情况"在非 active 节点上跑 `--strict`。**
这不是文档教的用法，但会发生。

---

## 对甲方案的影响

### 甲的方案：`--strict` = `delivery_acceptance`，非 active 就 exit 12

**风险评估**：

| 场景 | 影响 |
|---|---|
| 自动化脚本解析退出码 | **无影响**（没有这种脚本） |
| 人按文档"收工前查" | **无影响**（收工前契约应该 active） |
| 人为了"看看情况"在 review 节点跑 `--strict` | **会从 exit 0 变 exit 12** |

**第三种是真实存在的**（我自己就这么干过）。

### 但这恰恰是应该变的

**因为"在未批准的节点上跑收工检查，得到 ✓ 可以收工"本身就是错的。**

`system-status-cards` 是 review 状态，它的 `04-产出/SKIP.md` 自己写着
「要等契约 active 之后才存在」。

**一个还没批准的任务，被判"可以收工"，这是假阳性。**

**所以第三种"影响"不是副作用，是修复本身。**

---

## 一个必须同步的地方

`proof-three-checks:62` 写着：

> 2026-12-07 实测：真实节点上 `work-check --strict` **exit=0**

**改后这句话会过期**（如果那个节点不是 active）。

**必须同步更新，否则就是我们一直在批评的"文档与代码不一致"。**

---

## 给你的答复（甲）

**按你的方案做，`--strict` = `delivery_acceptance`。**

理由：
1. 没有自动化依赖，兼容性风险为零
2. 唯一"受影响"的场景正是要修的场景
3. 多一个 `--phase draft_review` 给草案阶段用，出路是通的

**但要包含三个附带改动**（否则会制造新的不一致）：

| # | 改什么 | 为什么 |
|---|---|---|
| 1 | `ref-commands` 退出码表加 12/13 | 不然代码返回 12，文档说 12 不存在 |
| 2 | `proof-three-checks:62` 的实测记录加日期标注 | 那句话在改后会过期 |
| 3 | `QUICKSTART` 加 `--phase draft_review` 的用法 | 否则草案阶段的人不知道怎么办 |

**这三条不在"只许改 orchestrate.py"的范围内，我明确批准你改。**

---

## 附：exit 码占用情况（你要的）

```bash
$ python -c "查 return die(N) 和 return N"
return die(N) 用到的码: [2,3,4,5,6,7,8,9,10]
return N     用到的码: [0,2,4,5,6,8,9]
```

**12 和 13 都是空的，可以用。**

（注：我之前用过 11，但那是配我那 38 行的，已经回滚了。11 现在也是空的。）
