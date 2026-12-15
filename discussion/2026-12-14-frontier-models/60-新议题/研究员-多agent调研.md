## 多 agent 协作与调度：外部调研

**结论：10 个 agent 同时干活，最先要防的不是“下一个谁说话”，而是“两个人都以为自己领到了同一单，并且都能写结果”。** ACAS 的 owner 三值值得保留：它回答“流程轮到人、agent，还是尚未就绪”。它不应同时承担“哪一个执行者已独占第几次尝试”和“谁有权签收”的职责。

这是源码阅读所得的并发风险，不是已观测事故：[owner](../../../01-core/scripts/orchestrate.py#L4377-L4395) 从节点事实推导类别；[账本保存](../../../01-core/scripts/orchestrate.py#L699-L735)接收整个字典、轮转备份再替换文件。即便每次写入都是原子的，A、B 同读版本 7、分别增加不同回单、依次写回，后写仍可能覆盖先写；备份不是领取事务。即便把所有状态写入串行化，两个 agent 在同一目录改文件仍是**另一种冲突**。本轮没有运行 ACAS、做并发压测或测量吞吐。

## 一、核心发现

### [1] LangGraph：流程位置用图表达，不必让主管模型猜下一步
**来源**：[Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)、[Subgraphs](https://docs.langchain.com/oss/python/langgraph/use-subgraphs) ｜ **类型**：官方文档 ｜ **可信度**：B  
**它解决什么问题**：有前置条件、分支和汇合的任务怎样决定下一步。  
**它怎么做的**：节点执行工作，边决定控制流，状态保存节点之间交换的数据；条件边可按当前状态路由。共享状态键的子图可直接作为节点，不共享键时在包装节点里做输入输出映射，子 agent 不必暴露整份消息历史。  
**能抄吗**：能。让 04-dispatch 表达“前置任务已验收才就绪”；子任务回传任务号、产物引用和结果，不把整个上游会话灌入每个 worker。  
**和 ACAS 的哪个模块对应**：04-dispatch 的依赖判定；01-core 的 owner 只作为路由条件之一。  
**它的边界在哪**：图状态能决定谁可运行，不能自动排除两次进程领取，也不锁文件；子图返回不等于通过 ACAS 验收。

### [2] AG2、CrewAI、MetaGPT：选发言人、分任务、验工序是三个不同决定
**来源**：[AG2 GroupChat](https://docs.ag2.ai/latest/docs/user-guide/advanced-concepts/groupchat/groupchat/)、[CrewAI Agents](https://docs.crewai.com/en/concepts/agents)／[Processes](https://docs.crewai.com/en/concepts/processes)、[MetaGPT 论文摘要](https://arxiv.org/abs/2308.00352) ｜ **类型**：官方文档／论文 ｜ **可信度**：B  
**它解决什么问题**：如何给 agent 职责，并决定谁先动。  
**它怎么做的**：AG2 的 Group Chat Manager 选择发言人并广播消息，轮询顺序由成员列表决定，组内名称须唯一。CrewAI 将 role、goal、backstory 分开，顺序流程按任务推进，层级流程则用 manager agent 或 manager LLM 分派。MetaGPT 把 SOP 编入角色之间的提示序列，靠中间交付物衔接工序。  
**能抄吗**：能。04-dispatch 的派单分开写“需要的能力”“允许的动作”“下一工序接受什么产物”；讨论可轮询，写入不能靠轮到发言来授权。  
**和 ACAS 的哪个模块对应**：04-dispatch 派单、03-scope 权限、02-proof 验收。  
**它的边界在哪**：角色描述不是可验证身份；manager 的认可不是独立证据。AG2 的结果不外推为所有微软 AutoGen 版本的行为。

### [3] Handoff 不是调用子 agent：是否归还控制权决定回单发给谁
**来源**：[OpenAI Agents SDK](https://openai.github.io/openai-agents-python/handoffs/)、[Swarm README](https://raw.githubusercontent.com/openai/swarm/main/README.md)、[Claude Agent SDK](https://platform.claude.com/docs/en/agent-sdk/subagents) ｜ **类型**：官方文档 ｜ **可信度**：B  
**它解决什么问题**：把任务交给专家后，原 agent 是退出当前对话，还是等待汇总？  
**它怎么做的**：OpenAI handoff 表现为转交工具，例如 transfer_to_refund_agent，可过滤接收方看到的输入；实验性 Swarm 已由 Agents SDK 取代。Claude SDK 用命名的 AgentDefinition 描述职责、提示和工具；子 agent 在独立上下文工作，父级收到最终消息，而不是完整内部工具轨迹。  
**能抄吗**：能。在 04-dispatch 区分 transfer（转移承办）与 delegate（父单仍负责汇总）；02-proof 要求显式产物引用，不能预设远端会回传完整日志。  
**和 ACAS 的哪个模块对应**：dispatch-note、receipt、owner。  
**它的边界在哪**：上下文隔离不等于文件系统隔离；SDK 的最终消息是执行者陈述，不是验收事件。

### [4] Anthropic：主管—工作者的收益来自真正可并行的搜索，不是人数
**来源**：[How we built our multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system) ｜ **类型**：厂商一手工程报告 ｜ **可信度**：B  
**它解决什么问题**：何时值得用 supervisor 拆任务、并行检索、最后合成。  
**它怎么做的**：主 agent 规划和汇总，worker 独立查不同方向。厂商报告其内部研究评测比单 agent Claude Opus 4 高 90.2%；对复杂研究查询，相关并行优化使研究时间最多缩短 90%。另一个分母不同的数字是：多 agent 系统约消耗普通聊天的 15 倍 token，**不是单 agent 研究的 15 倍**。  
**能抄吗**：部分能。06-research 允许多个只读检索任务并行；05-metrics 同时记总 token、墙钟时间、重复来源、最终验收率，对同一任务设单 agent 对照。  
**和 ACAS 的哪个模块对应**：06-research、04-dispatch、05-metrics。  
**它的边界在哪**：内部研究评测不是 ACAS 编程基准。“最多缩短”不是平均延迟；不支持把改同一文件的十个任务并发化。

### [5] Temporal、Celery、Airflow：心跳、幂等、依赖各有自己的判据
**来源**：[Temporal 超时与心跳](https://docs.temporal.io/encyclopedia/detecting-activity-failures)／[Activity 幂等](https://docs.temporal.io/activity-definition)、[Celery Tasks](https://docs.celeryq.dev/en/stable/userguide/tasks.html)、[Airflow Tasks](https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/tasks.html)、[RabbitMQ 死信](https://www.rabbitmq.com/docs/dlx) ｜ **类型**：官方文档 ｜ **可信度**：B  
**它解决什么问题**：区别“没人领”“领了没响应”“跑失败了”“上游没完成”，且重试时不重复产生业务效果。  
**它怎么做的**：Temporal 区分排队至开工、单次执行、整体时限与 heartbeat timeout；Celery 明说延迟确认以任务幂等为前提，不能靠 ack 承诺副作用只发生一次。Airflow 显式声明上下游；RabbitMQ 可按拒绝或超投递上限等原因转死信，死信不等于业务已经解决。  
**能抄吗**：能。04-dispatch 区分稳定的 task_id 和每次领取的 attempt_id；领取以事务或条件更新完成，按任务和逻辑动作去重副作用，旧 attempt 回来只能留痕、不能提交当前结果。把续租、进度、待人输入分开；预算耗尽转人工队列，保留最后一次原因。以上是组合借鉴，不要求安装四套系统。  
**和 ACAS 的哪个模块对应**：04-dispatch 运行记录、01-core 事实存储、05-metrics 队列延迟。  
**它的边界在哪**：心跳证明进程能应答，不证明任务有进展；断网可能使成功的操作看似失败。远端不支持幂等键或结果查询时，超时只能标“结果未知、先对账”，不能盲重发。

### [6] 同文件并发不是聊天协议问题：隔离写入，再在合并点验证
**来源**：[GitHub Merge Queue](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue) ｜ **类型**：官方文档 ｜ **可信度**：B  
**它解决什么问题**：两项改动分别绿，合在一起却不成立。  
**它怎么做的**：队列在最新目标分支及前面排队改动的组合上执行必需检查，CI 须处理 merge group。它验证的是组合结果，而非两份各自为绿的声明。  
**能抄吗**：能。03-scope 保留声明写集；相交任务要么互斥，要么分配隔离工作区。02-proof 把最终组合版本的标识和验收证据关联，同一变更不能凭分支旧报告进主线。  
**和 ACAS 的哪个模块对应**：03-scope 工作区与写权限；02-proof 组合验收。  
**它的边界在哪**：合并队列不能救回共享目录里已经互相覆盖的未提交文件，也不能自动判断两段无文本冲突的业务语义是否相容。

### [7] 插件发现、依赖倒置和渐进启用：三者不是同一件事
**来源**：[PyPA 插件发现](https://packaging.python.org/en/latest/guides/creating-and-discovering-plugins/)、[Ports & Adapters 原文](https://alistair.cockburn.us/hexagonal-architecture/)、[OpenFeature Provider 规范](https://openfeature.dev/specification/sections/providers/) ｜ **类型**：官方文档／架构原文／规范 ｜ **可信度**：B／B／A  
**它解决什么问题**：安装一个后端而不用修改核心，并能对一部分任务试用或停用它。  
**它怎么做的**：Python 包可声明 entry point，宿主枚举指定 group，再按需加载；六边形架构由核心定义所需端口，由外围翻译技术细节。OpenFeature 把 flag 求值接口与其 provider 分开；是否启用与插件是否已安装是两个维度。  
**能抄吗**：能。将拟议的 acas.executors 注册组放在适配器发行包；启动检查名称、端口版本、能力冲突。按任务启用、排空在途任务、停止接单、再卸载；保留旧 attempt 的历史，不让卸载抹掉审计。  
**和 ACAS 的哪个模块对应**：01-core 的端口、04-dispatch 的运行时注册、根目录 check_pluggable.py 的验收范围。  
**它的边界在哪**：entry point 不是沙箱；flag 关掉不证明物理卸载仍能启动。可选实现缺失可以降级，强制范围或验收策略缺失必须拒绝，不能静默放行。

### [8] MCP 与 A2A 分层：调用工具和委派远端任务不是同一协议
**来源**：[MCP 规范](https://modelcontextprotocol.io/specification/2025-11-25)／[授权规范](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization)、[A2A 规范](https://a2a-protocol.org/latest/specification/)／[项目治理说明](https://raw.githubusercontent.com/a2aproject/A2A/main/README.md) ｜ **类型**：规范／官方项目文档 ｜ **可信度**：A（规范）、B（治理说明）  
**它解决什么问题**：如何对接不同运行时，同时避免把能力声明、登录态和任务完成混为一谈。  
**它怎么做的**：MCP 的主要面是 tools、resources、prompts，HTTP 授权涉及资源服务器与授权服务器。A2A 用 Agent Card 发布接口、技能和安全要求，用消息、Task、状态与产物表达远端协作；支持查询任务及请求取消。A2A 是 Google 贡献给 Linux Foundation 的开放项目，不是仅限 Google agent 的 API。  
**能抄吗**：能。ACAS 查资料或调用工具可接 MCP；把整单委托给外系统则优先对齐 A2A 的任务、产物和能力模型。入口把**经验证的调用主体**映射到本地授权，再记录 provider、remote_task_id、session_id，不能把后两者当凭据。  
**和 ACAS 的哪个模块对应**：03-scope 身份与权限、04-dispatch 远端任务、02-proof 产物回收。  
**它的边界在哪**：MCP 工具可以包一层 agent，但 MCP 不会替这个工具定义统一派单语义；A2A Card 也不是对持有者身份的证明。远端 completed 是待验事实，不能直接写 accepted。

### [9] AGNTCY、AgentConnect：发现目录可以独立，发现结果不是授权
**来源**：[AGNTCY 官方目录](https://docs.agntcy.org/)、[AgentConnect 项目 README](https://raw.githubusercontent.com/agent-network-protocol/AgentConnect/main/README.md) ｜ **类型**：官方项目文档 ｜ **可信度**：B  
**它解决什么问题**：在不知道对方厂商时，怎样找符合条件的 agent。  
**它怎么做的**：AGNTCY 将 Agent Directory Service、OASF 描述框架分开；AgentConnect 则是 Agent Network Protocol（ANP）的多语言 SDK 和参考实现。它们不是同一个项目，也不能因名称相近就认定能互相验证身份。  
**能抄吗**：部分能。在 04-dispatch 引入能力目录（技能、版本、端点、可选能力）；03-scope 另外维护被信任的 provider/主体及允许动作。目录能推荐候选，不能给候选签发写权限。  
**和 ACAS 的哪个模块对应**：派单候选选择与范围授权。  
**它的边界在哪**：未找到它们已构成唯一事实标准的证据；没有在 ACAS 上验证跨项目凭据互认，不建议把发现服务设成首个外部接入的硬前置。

### [10] OpenAI Responses 声明一次执行可用的工具，不是跨厂商 agent 注册表
**来源**：[OpenAI Python SDK 请求类型源码](https://raw.githubusercontent.com/openai/openai-python/main/src/openai/types/responses/response_create_params.py) ｜ **类型**：代码 ｜ **可信度**：A  
**它解决什么问题**：如何明确一次模型调用的指令、可用工具以及选择范围。  
**它怎么做的**：请求定义有 instructions、tools 和 tool_choice；这是一次执行得到的能力集合。它与 Agents SDK 的对话 handoff、与 A2A 的服务发现处于不同层次。  
**能抄吗**：能。运行适配器把契约授权翻译成当次调用的工具白名单；receipt 同时记录实际使用的能力。不要把“提供商支持这个工具”解释成“本单有权使用”。  
**和 ACAS 的哪个模块对应**：03-scope、04-dispatch 的 OpenAI 适配器、02-proof。  
**它的边界在哪**：工具列表不是多租户权限裁决、任务队列或主体证明。本次未取得 Assistants 迁移指南的可读正文，不据此报告停服日期或兼容保证。

## 二、四个方向的对照表

| 方向 | 主流做法（限本次样本） | ACAS 现状 | 差距 | 能抄什么 |
|---|---|---|---|---|
| 多 agent 编排 | pipeline 固定工序；supervisor 动态拆分汇总；hierarchical 多层管理；swarm/handoff 局部转移控制 | owner 推导 human/agent/setup，契约管一单 | agent 类别不是已领取的具体主体；“委派”和“移交”回收责任不同 | 先表达依赖边、汇合条件和父子责任。固定流程用图；开放检索用主管；对话转专家用 handoff，不用一个万能 manager |
| 调度与队列 | 原子领取、限时尝试、心跳、幂等效果、失败隔离 | 有节点、回单、事件、指纹及时间线索 | 观察“好像没动”不等于有权重派；先成功后断网会重复执行 | 分开 queue_wait、run_timeout、heartbeat、等待人工；稳定任务键＋尝试代数＋过期回单隔离 |
| 组件化 | 核心端口、可选 provider、发现机制、运行时契约测试 | 六个业务主题包，关键 CLI 行为仍集中于同一脚本；用户说明现有拔插检查偏文档 | 删文档通过不能证明缺 SDK 时可启动、运行中可排空 | 最小核心独立运行；每个可选实现都做缺席、加载、故障、排空四项测试 |
| 跨系统 | MCP 工具、A2A 任务、目录发现、各厂商 API | session id 能关联会话，契约与验收已有领域语义 | 关联键不认证主体；各系统的“完成”不等价 | 内部统一任务端口，外部按能力映射；鉴权与本地验收不能外包给远端状态 |

## 三、模块划分建议

**不建议先把“6 包 × 32 功能”推倒重数。** 现有六包适合回答“人去哪找规则”，不是六个天然可独立卸载的运行单元。建议保留文档入口，优先按**谁拥有事实、谁允许失败、谁可以替换**切运行边界；下表是研究判断，不是已经存在的代码布局。

| 现有入口 | 建议的运行边界 | 去掉它，什么必须仍成立 |
|---|---|---|
| 01-core | 最小内核：任务/契约 ID、契约版本、事实存储端口、状态迁移和最终接受决定。存储实现应保证条件更新或有唯一串行写者；owner 保持只读投影 | 不装任何外部 SDK，仍能读历史、核对本地契约；内核不 import LangGraph、CrewAI 或 DSH |
| 02-proof | 核心保留“何种证据方可签收”的接口和拒绝规则；具体验证器可插拔 | 拔掉必需验证器应得到“无法验收”，而不是绿灯；历史证据仍可读 |
| 03-scope | 核心保留主体、允许动作、资源范围的决策；工作区隔离、写集分配与凭据验证由适配器执行 | 缺隔离能力的执行器只能接与其能力匹配的单，不能悄悄退回共享可写目录 |
| 04-dispatch | **最该拆的包**：①编排政策决定哪项就绪；②调度运行时原子领取、续租、重试与对账；③执行器适配器承担各厂商 I/O。前两者不直接调 SDK | 拔掉 CrewAI 不影响 DSH；拔掉调度器仍能手工处理单 agent 契约，但不得假装仍有自动恢复能力 |
| 05-metrics | 订阅事实，计算时延、成本、成功率；硬性预算授权留在派发前，不依赖报表消费者在线 | 停用指标不影响已授权任务；不可因此失去预算上限 |
| 06-research | 作为任务模板/能力包，而非必须启动的基础服务 | 卸载后核心无需认识“研究员”，其他角色能派单；已完成研究单仍能解释 |

**十人并发时的验证顺序**：① 两个 worker 同领一单，只有一个拿到可提交的 attempt；② A 过期、B 接手，迟到的 A 不能覆盖 B；③ 不同任务写同一资源，派发前隔离或互斥，合并后重验；④ worker 完成、验证器离线，只能是待验；⑤ 重放同一回单，不重复签收或扣费。这五条的预期均不取决于选哪家 SDK。没有压力测试依据，不能宣称 JSON 一定撑不住十人；即使低吞吐，上述竞态也只需要两人。

## 四、接入其他 agent 系统的最小改动面

以下路径**均为建议，未创建**。按“公共切口一次，第二家接入不再碰公共代码”判断改动面，而不是许诺首次接入只改一个文件。

| 文件或接口 | 第一次建立切口 | 第二家接入时 |
|---|---|---|
| 01-core/scripts/orchestrate.py（现有 CLI） | 保留旧命令；委派入口调用统一服务，回单走现有验收路径；不增加厂商 if/else | 不改 |
| acas/ports/executor.py（建议新增） | 定义 capabilities、submit(envelope)、get_status(handle)；cancel 和流式事件为可选能力。Envelope 至少含 task_id、attempt_id、幂等键、契约版本、允许动作、截止时间；handle 是不透明远端引用 | 不改；不能支持的能力显式报告 unsupported |
| acas/dispatch/registry.py 和运行记录（建议新增） | 从 acas.executors entry points 发现实现；维护主体到 provider 的授权映射引用、任务及尝试到远端 handle 的绑定；幂等提交/迟到结果由调度层统一判定 | 配置启用新 provider，不改规则；凭据只引用受管身份，不写入回单 |
| 外部包 acas_langgraph/executor.py＋该包 pyproject.toml（示例） | 翻译 graph 输入、线程/运行引用、结束/中断为 ACAS 状态；CrewAI adapter 则翻译 crew/task 结果。远端没有持久句柄或取消能力就如实暴露，不能编造 | **只新增该适配器包、注册元数据和实例配置**；已有 A2A 服务优先复用一个 A2A adapter，不为每家重造网络协议 |
| tests/contracts/test_executor.py；现有 check_pluggable.py | 公共黑盒用例：同键重派、超时后对账、暂停待人、结果重复、取消不支持、凭据不足、卸载后核心仍运行。额外固定“远端 completed 但缺证据 → 不得 accepted” | 同一组测试跑新适配器，加厂商特有 fixture；不为特例放宽核心判据 |

**身份的最小区分：** agent_id 标记执行者；principal 是通过认证且有授权的主体；session_id 用来关联一次会话；task_id 表示委托；attempt_id 表示这次领取。多会话可属于同一主体，一个主体也可运行多个 agent。身份来自可信连接及凭据校验，不来自 agent 自报名字或卡片描述。

## 五、查过的来源

正文链接均已取得内容。A 表示读到规范原文或源码，不代表实跑；B 表示读官方文档、原始论文摘要或工程报告，未验证实现。没有以二手转述补齐数字。

- 编排：[LangGraph 图](https://docs.langchain.com/oss/python/langgraph/graph-api)、[子图](https://docs.langchain.com/oss/python/langgraph/use-subgraphs)、[AG2](https://docs.ag2.ai/latest/docs/user-guide/advanced-concepts/groupchat/groupchat/)、[CrewAI 角色](https://docs.crewai.com/en/concepts/agents)、[流程](https://docs.crewai.com/en/concepts/processes)、[Agents SDK](https://openai.github.io/openai-agents-python/handoffs/)、[Swarm](https://raw.githubusercontent.com/openai/swarm/main/README.md)、[Claude SDK](https://platform.claude.com/docs/en/agent-sdk/subagents)、[MetaGPT](https://arxiv.org/abs/2308.00352)、[Anthropic 工程报告](https://www.anthropic.com/engineering/multi-agent-research-system)，均 B。
- 调度与冲突：[Temporal 超时](https://docs.temporal.io/encyclopedia/detecting-activity-failures)、[幂等](https://docs.temporal.io/activity-definition)、[Celery](https://docs.celeryq.dev/en/stable/userguide/tasks.html)、[Airflow](https://airflow.apache.org/docs/apache-airflow/stable/core-concepts/tasks.html)、[RabbitMQ](https://www.rabbitmq.com/docs/dlx)、[GitHub merge queue](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue)，均 B。
- 组件化：[PyPA](https://packaging.python.org/en/latest/guides/creating-and-discovering-plugins/) B、[六边形架构](https://alistair.cockburn.us/hexagonal-architecture/) B、[OpenFeature](https://openfeature.dev/specification/sections/providers/) A。
- 协议：[MCP](https://modelcontextprotocol.io/specification/2025-11-25) A、[MCP 授权](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization) A、[A2A 规范](https://a2a-protocol.org/latest/specification/) A、[A2A 项目](https://raw.githubusercontent.com/a2aproject/A2A/main/README.md) B、[AGNTCY](https://docs.agntcy.org/) B、[AgentConnect](https://raw.githubusercontent.com/agent-network-protocol/AgentConnect/main/README.md) B、[Responses 请求类型](https://raw.githubusercontent.com/openai/openai-python/main/src/openai/types/responses/response_create_params.py) A。
- 未取得可用正文，不作依据：[Assistants 迁移旧址](https://platform.openai.com/docs/assistants/migration)、[迁移地址](https://developers.openai.com/api/docs/assistants/migration)、[Responses 迁移指南](https://developers.openai.com/api/docs/guides/migrate-to-responses)、[AGNTCY 身份服务候选地址](https://docs.agntcy.org/identity/identity-service/)。
- 本地定位：[CLI](../../../01-core/scripts/orchestrate.py)、[拔插检查入口](../../../check_pluggable.py)及六个 SKILL 包入口；包名和 CLI 符号已定位，未逐项审计 32 个功能，也未验证提交哈希。

## 六、我没查到的 / 业界也没共识的

- **没有证据支持一个统一调度拓扑。** 同一批项目里就同时存在固定 DAG、经理委派与 handoff。差别是任务是否可预分解、能否独立写入、是否需要父级回收，不是哪个架构“更先进”。
- **没有找到通用的“跨框架恰好执行一次”。** 网络超时、远端不可查询、外部副作用不可撤销时，本地任务去重不足以给出这个保证。也没有找到由上述对话框架自动提供的跨进程文件所有权机制。
- **有开放规范，不等于有唯一事实标准。** MCP、A2A、OASF、ANP 的对象和治理不同；本轮没有市场份额、全厂商兼容性或凭据互认测试，不能说“接一个就能管所有 agent”。
- **没有 ACAS 的十并发实测或跨厂商成本对照。** 最值得带进下一轮的不是 90.2% 这个数字，而是一个反例：两个执行者均拿到绿灯时，谁的回单能改变事实、另一个会收到什么明确结果？如果回答仍是“最后写入者”，部署调度中心只会放大单 agent 时代的缺口。
