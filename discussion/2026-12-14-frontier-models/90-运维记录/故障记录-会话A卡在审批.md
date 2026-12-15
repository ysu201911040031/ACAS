# 故障记录：会话 A 卡在权限审批（已解除）

> 时间：2026-12-14 22:26–22:28
> 会话：`session-097acb5c-e195-454f-9d0b-e44cb702d422`（Claude Opus 5.5）

## 现象

A 从 **21:59:06 到 22:26:06，整整 27 分钟零写入**：

| 判据 | 值 |
|---|---|
| session 日志 mtime | `21:59:06.819`（不动） |
| 缓存 json mtime | `21:59:11.602`（不动） |
| `openTurnStartSeq` | `46`（非 None，未闭合） |
| `pendingCalls` | `{call_c6513e...: 1797256746587}` = 21:59:06.587 |
| git 锁 | 无 |
| 编译进程 | 无 |

按 SOP 三条判据，判定为「真卡死」。

## 根因：不是卡死，是在等一个人点审批

我把事件流最后几个事件拉出来才看到真相：

```
step/start          seq=58
assistant/message   seq=59  step=2  types=['tool-call']
tool/call           seq=60  name=run_code
approval/asked      seq=61   ← 停在这里
```

`approval/asked` 的内容：

```json
{
  "id": "70400076-82a4-4dcf-8e5b-e726677b7582",
  "toolName": "run_code",
  "callId": "call_c6513e69564d49f48dc4bbdb87f7c231",
  "reason": "escalate sandbox to danger-full-access: 工作区沙箱无法为 H:\\agent\\ACAS
             设置 ACL（Win32 错误 5），导致只读程序无法启动；
             本次程序只读取圆桌章程文件，不做任何写入。"
}
```

**A 请求把沙箱提升到 `danger-full-access`，理由写得很清楚**：

```json
{"justification": "工作区沙箱无法为 H:\\agent\\ACAS 设置 ACL（Win32 错误 5），
                   导致只读程序无法启动；本次程序只读取圆桌章程文件，不做任何写入。",
 "sandbox_permissions": "danger-full-access"}
```

它在等一个不存在的人点「允许一次」。

## 为什么派单工具的"自动提权"没兜住

派单日志（`r1-A-retry.log`）：

```
22:15:04 [lane0] 访问模式已是完全权限
```

**它看到"已是完全权限"就跳过了提权动作。** 但 A 在 step 2 发出的是一个
**调用级**审批请求（`sandbox_permissions: danger-full-access` + `justification`），
不是会话级设置。

`22:14` 那次重派失败（`填字 0 字符`）也是同一个原因——页面处于审批等待态，输入区不接受新内容。

## 处置

```bash
# 1. 先探测（不点）
python dsh_approve_do.py --workspace ACAS \
    --session 097acb5c-... --approval-id 70400076-... 
# → 审批 UI: {"allowCount":1,"denyCount":1,"allowText":"允许一次","denyText":"拒绝"}
#   会话行: "等待审批 | who are you | 待审批"

# 2. 确认无误后点击
python dsh_approve_do.py --workspace ACAS \
    --session 097acb5c-... --approval-id 70400076-... --execute
# → 点击结果: {"ok":true,"clicked":"允许一次"}
#   点击后 UI: {"allowCount":0,"denyCount":0}     ← 卡片消失
#   结果: PASS
```

## 恢复验证（这是关键，不能只看点击返回 PASS）

```bash
$ # 45 秒后
turnBoundary: {'openTurnStartSeq': 46, 'lastStepStartSeq': 67, 'lastTurn': 4}
pendingCalls: {'call_4356f161...': 1797258482238}    # ← 换了新的 callId，时间戳 22:28:02
json mtime: 22:28:07
事件流 mtime: 22:28:02
```

**判据（三条都要）**：
1. `lastStepStartSeq` 从 58 推进到 67 → 说明 step 2 已完成，进入后续步骤
2. `pendingCalls` 的 **callId 变了**（`c6513e` → `4356f16`）→ 说明旧调用已结算，这是新调用
3. mtime 追上当前时间 → 真的在写

**只看「点击返回 PASS」是不够的**——卡片消失也可能只是 UI 刷新。
必须看 `lastStepStartSeq` 有没有推进。

## 这次学到的（要补进 SOP）

### 教训 1：`pendingCalls` 非空 ≠ 卡死，要再看一个事件

原来我的判定是「`pendingCalls` 非空 + mtime 不动 = 卡死」。
**这次错了一半**：它确实不推进，但原因是**在等人**，不是死了。

**判别方法：解压事件流，看最后一个事件是不是 `approval/asked`。**

```python
from compression import zstd
for line in zstd.open(path,'rt',encoding='utf-8'):
    e=json.loads(line)
print(e['type'])     # ← 最后一个事件
# 'approval/asked' → 在等人点，不是卡死
# 'tool/call'      → 工具没返回，可能真卡死
# 'step/start'     → 模型请求中，在算
```

### 教训 2：派单工具的「访问模式已是完全权限」不等于不会再有审批

会话级 = 完全权限，但**调用级**仍可能请求 `danger-full-access`。
两个层级是独立的。

### 教训 3：重派填字 0 字符，先查有没有审批面板挂着

我 22:14 重派一次，报 `填字长度不符：期望 1310，实际 0`。
当时我以为是"输入区被占用"。实际上就是**审批面板盖住了输入区**。

**顺序应该是：发现 mtime 不动 → 看最后一个事件 → 若是 `approval/asked` 就先点审批，别重派。**

### 教训 4：这解释了 C 在 22:00 之前遇到的那批失败

C 的历史记录（`session-292fde74` turn 3）说：

> | Claude Sonnet 5.5 | `PI_AI_ERROR` | Model refused the request |
> | Claude Opus 5.5 | `PI_AI_ERROR` | Same as Sonnet |

而 C 最终诊断是"自定义提示词注入导致拒答"。**但根据今天这次观察，
那批失败可能还有另一个原因：审批面板挂太久，请求超时后报成 PI_AI_ERROR。**

我不能确认这一点（那次的事件流我没查），所以标 `[推测]`。
但它是一个值得复查的方向——**"模型拒答"和"审批超时"在日志上可能长得一样。**
