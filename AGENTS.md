# AGENTS.md

本文件适用于整个 `ops-platform` 仓库。进入子目录工作时，还必须读取并遵循距离目标文件最近的 `AGENTS.md`；子目录规则可以收紧本文件，但不能放宽安全边界。

## 项目目标

`ops-platform` 是内部运维平台，目标是把应用发布、容器观测、资源管理、定时任务、审计和运维工具沉淀为可追踪、可验证、可恢复的工作流。

- 前端：`ops-frontend/`，Vue 2.7、Element UI、Vue Router、Vuex、Axios。
- 后端：`ops-backend/`，FastAPI、SQLAlchemy、Pydantic Settings、APScheduler。
- 数据源：MySQL。
- 外部系统：Jenkins、Kubernetes、华为云 ECS/CES/SWR、RabbitMQ。
- 部署：`docker-compose.dev.yml` 用于本地开发，`docker-compose.yml` 用于生产式部署。

开始修改前先阅读 [README.md](README.md)、[ARCHITECTURE.md](ARCHITECTURE.md) 和目标模块附近的说明。

## 工程工作闭环

每项工作按以下顺序推进。简单改动的关键证据保留在对话、提交说明或现有模块文档中；复杂或高风险任务在持续更新的 ExecPlan 中维护目标、进度、决策、验证和复盘：

1. **目标/验收**：写清用户问题、范围、非目标和可观察的完成条件。含糊处优先从代码与现状求证；只有会改变行为或风险边界时才询问。
2. **决策**：记录关键取舍、替代方案和原因。可逆的小决策直接推进；不可逆或高风险决策先确认。
3. **架构与约束**：确认调用链、数据模型、权限、外部副作用、时间语义和兼容性。检查 [docs/constraints.md](docs/constraints.md)。
4. **小步实现**：保持变更最小、可审阅；先完成一个闭环，再扩展。沿用现有模式，不为局部需求引入新框架。
5. **验证**：按风险执行静态检查、自动化测试、构建和必要的人工验证。遵循 [docs/verification-guide.md](docs/verification-guide.md)。
6. **运行观测**：明确上线后看哪些日志、状态、指标和审计记录，以及异常时如何停止或恢复。遵循 [docs/operations-runbook.md](docs/operations-runbook.md)。
7. **复盘**：记录实际结果、偏差、遗留风险和后续动作，不能用“命令成功”替代业务验收。
8. **更新约束**：若本次工作发现了可复用规则、事故模式或验证缺口，更新相应 `AGENTS.md`、架构、约束或运行手册。

简单局部改动在回复、提交说明或现有模块文档中完成闭环，无需单独创建计划。复杂或高风险任务应按 [PLANS.md](PLANS.md) 创建并维护 ExecPlan；用户明确要求实施方案时也使用这一格式。计划的触发与记录方式见下文“设计与验证记录”。

## 开始前检查

1. 使用 `git status --short` 和相关 diff 识别用户已有改动，不覆盖、不回退、不格式化无关文件。
2. 使用 `rg`、`rg --files` 搜索代码，确认 API、服务、模型、SQL 和前端消费者的完整调用链。
3. 将需求改写为可验证的完成条件，并标出数据库、权限、并发、外部系统和生产影响。
4. 查看目标目录是否有更近的 `AGENTS.md` 和 `ARCHITECTURE.md`。

## 高风险边界

除非用户明确要求并确认目标环境，否则不得：

- 触发预发或生产 Jenkins Job。
- 更新 Kubernetes Deployment、删除 Pod、滚动发布或回滚。
- 向 RabbitMQ 投递消息。
- 执行华为云真实写操作或大规模同步。
- 执行生产 SQL、修改历史数据、删表或全量建表。
- 启停生产 Compose、重启生产服务或修改生产 `.env`。

诊断优先读取代码、脱敏日志样例和本地配置模板。不得为了验证功能调用真实生产写接口。生产后端发布没有自动回滚；MQ 投递成功也不代表消费者完成业务处理。

## 全局工程约束

- 时间统一使用 `Asia/Shanghai` 语义；后端优先复用 `app.core.timezone.beijing_now` 与 `format_datetime`。
- 认证与授权以服务端为最终边界，不能只依赖前端菜单、按钮隐藏或路由元数据。
- API 保持现有 `{code, msg, data}` 契约，前端通常读取请求封装后的 `res.data`。
- 外部请求必须有超时；非幂等写操作不得自动重试，除非有明确幂等键和验收依据。
- 数据库会话必须可靠关闭；写失败时回滚；后台线程异常必须记录且反映到业务状态。
- 不在代码、日志、文档、截图或测试输出中写入 Token、密码、AK/SK、kubeconfig、数据库密码、MQ 凭据和消息正文。
- 所有生产动作应具备发起人、目标环境、批次或任务标识、开始/结束时间、逐项结果和可检索日志。
- APScheduler 运行在后端进程内。生产默认后端单实例；增加副本前必须先实现分布式锁或独立调度器。
- 响应式样式限定在目标页面或专用 class，不能用宽泛全局媒体查询影响其他模块。

更完整的不变量、保护措施和证据位置见 [docs/constraints.md](docs/constraints.md)。

## 数据库变更

数据库结构调整必须同时考虑新旧环境：

1. 新环境完整结构维护在 `ops-backend/app/sql/001_init_schema.sql`。
2. 已有环境增加独立、可审核、可重复判断的增量 SQL。
3. 不假设后端启动会执行 `ALTER TABLE`；当前启动流程只创建缺失表。
4. 未经明确授权，只生成 SQL 文件，不连接或修改真实数据库。
5. 在相关迁移文档中写明升级顺序、兼容窗口、验证查询和回退方案；属于复杂或高风险任务时，同步维护 ExecPlan。

## 设计与验证记录

简单局部改动的需求、关键取舍、验证结果和上线观察点留在对话、提交说明或现有模块文档中。复杂或高风险任务在开始实现前，于 `docs/exec-plans/active/` 创建 ExecPlan。涉及多个模块或阶段、数据迁移、外部副作用或恢复策略时，应结合影响面判断是否触发；任务规模较小但风险较高时同样使用计划。

ExecPlan 是持续更新的计划（living document），用于记录目标、上下文、里程碑、进度、发现、决策、验证和复盘。同一任务持续更新同一份计划，不按提交、评审或局部修复新增过程文档。完成后补齐结果与复盘，由用户决定是否保留或归档。

任务内决策记录在对应 ExecPlan 的 Decision Log 中；无需计划的简单改动则保留在对话、提交说明或现有模块文档中。会长期影响多个模块、接口、数据模型、部署或安全边界的决定，按 [docs/decisions/README.md](docs/decisions/README.md) 建立 ADR。

## 常用验证

后端改动至少执行：

```powershell
python -m compileall -q ops-backend/app
```

前端改动至少执行：

```powershell
cd ops-frontend
npm run lint
```

涉及构建、路由、样式或依赖时再执行：

```powershell
cd ops-frontend
npm run build:prod
```

交付前执行：

```powershell
git diff --check
git status --short
```

当前仓库没有完整后端自动化测试套件。高风险逻辑应补充最小、可重复、无外部副作用的测试或 smoke test；没有覆盖的真实环境验证必须明确说明。

## 完成定义

只有同时满足以下条件才算完成：

- 验收条件有对应实现和证据，非目标未被意外改变。
- 权限、失败路径、超时、并发、时间和数据兼容性已检查。
- 相关验证已执行并记录；跳过项说明原因和剩余风险。
- 运行观测与恢复路径清楚，不需要靠猜测判断任务是否成功。
- 数据库升级、配置变更、服务重启、历史数据影响已明确。
- 文档与代码一致；新发现的长期规则已写回约束。

编码规范、审查方法和反馈闭环分别见 [docs/coding-standards.md](docs/coding-standards.md)、[docs/code-review.md](docs/code-review.md) 和 [docs/feedback-loops.md](docs/feedback-loops.md)。
