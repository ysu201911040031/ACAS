# B 路终止决定（含证据）

> 时间：2026-12-14 22:42
> 会话：`session-35779661-356a-4f09-8932-bf84c284bf0c`（`gemini-4-carbon`）

## 事实

| turn | 结果 | 证据 |
|---|---|---|
| 1 | 正常 | 「当前只有我在线，暂无其他协作成员」 |
| 2 | 正常 | 「已切换至 gemini-4-carbon 恢复在线」 |
| **3**（本轮 R1 首派） | **10 步后 400** | `turn/end reason=error INVALID_REQUEST`，已跑 19 次 run_code |
| **4**（本轮 R1 重试） | **1 步就 400** | `inputTokens:0, outputTokens:0`，请求没发出去 |

## 关键证据：这不是全局故障，是这个会话的问题

我扫了全机 **133 个会话文件**，含 `INVALID_REQUEST + api_error` 的只有 **7 条**：

```
session-292fde74-...  [tool/result(turn3), assistant/message(turn3)]   ← C，当时在调查这个报错
session-35779661-...  [attempt(1), end(1), attempt(3), end(3), attempt(4), end(4)]  ← B，3 次
```

**B 这一个会话占了 6/7 条，而且从 turn 1 就开始。** 所以不是供应商宕机，
是这个会话的上下文里有某种东西让 `modelfold-gemini` 网关持续返回 400。

## 上下文数据（排除了"超长"这个假设）

```
contextBreakdown: surfaceTokens 145111
                   systemTokens 24755 + toolsTokens 628 + messageTokens 120356
contextPressure:  surfaceTokens 148813 / contextWindow 1000000 / pressureTokens 0
```

**148K / 1M = 14.9%，压力 0。** 不是超长导致的。

## 决定

**B 路终止，不再重试。** 理由：

1. 已重试 1 次（turn 4），1 步就 400，说明不是间歇性抖动。
2. 继续重试的期望收益低、成本高（每次要起浏览器、占内存、耗时）。
3. **B 不是没有产出**——它 turn 3 跑了 10 个 step，留下 15,087 字符 reasoning，
   含 5 条独立发现，其中 2 条是我和 C 都没有的、1 条直接推翻我和 C 的共同结论。
4. 用户要求"挂到明早 8 点"，但**不意味着可以在死路上耗**。

## B 的有效产出（已提取、已逐条验证）

| # | 发现 | 验证结果 |
|---|---|---|
| 1 | `taskflow` 的派单超出契约 out_of_scope（S5/S6/UI 明确说"不做"，实际全做了） | ✅ 我验证成立（`src/TaskLog.*` 存在、`editor/` `ui/` 目录存在、`_dispatch` 481 文件） |
| 2 | ACAS 没有 completed/closed 状态，`owner` 会永远报同一个值 | ✅ 验证成立（`STATES = ("draft","review","active","rejected")`） |
| 3 | `cmd_claim` 允许执行方自己写验证命令，是自证不是他证 | ✅ 验证并同意（`--verify` 和 `--expect` 都由执行方给） |
| 4 | `contract-extend` 也用 cwd，是 qss 镜像卡 draft 的根因 | ✅ 验证成立（2036 行 `_workdir(a.node, base)`） |
| 5 | `taskflow` 的 CONTRACT.md 是 active，推翻"镜像永远 draft" | ✅ 验证成立（三节点对比表） |

## 最终决议里怎么写 B

按事实写，不美化也不贬低：

> **成员 B（`gemini-4-carbon`）因供应商 400 错误两轮中断（turn 3 跑完 10 步后断、turn 4 一步即断），
> 未交出格式化答案。其分析过程（15,087 字符 reasoning）已提取，
> 5 条独立发现经主持人逐条验证全部成立，其中 2 条为其他两方所未发现。
> 因此 B 的贡献按"已验证的发现"计入，但**不计入"三方独立交叉验证"**——
> 因为它没有机会看到 A 和 C 的答案，也没有机会自我复核。**
