# ExecPlan 规范

ExecPlan 用于复杂或高风险任务，也用于用户明确要求的实施方案。计划是持续更新的文档（living document），记录目标、上下文、里程碑、进度、发现、决策、验证和复盘，使不了解上下文的人仅凭仓库内容也能继续推进、验证和恢复。具体触发条件见 [AGENTS.md](AGENTS.md)；简单局部改动无需单独创建计划。

## 生命周期

1. 按 `AGENTS.md` 判断任务触发 ExecPlan 后，在开始实现前于 `docs/exec-plans/active/YYYY-MM-DD-short-name.md` 创建计划。
2. 实施期间持续更新 `Progress`、`Surprises`、`Decision Log` 和验证证据。
3. 需求变化时先修订验收、范围和计划，再继续实现。
4. 完成后填写 `Outcomes` 与复盘，由用户决定是否保留或归档至 `docs/exec-plans/completed/`。
5. 若形成长期规则，同步更新 `AGENTS.md`、架构、约束、验证或运行手册。

## 计划粒度

- 一份 ExecPlan 对应一个可独立验收的需求、故障闭环或高风险变更，不对应一次提交、一次评审或一次样式微调。
- 同一功能在实现期间出现的补充需求、修复和验证结果，应持续更新原计划的进度、决策与复盘；只有范围、风险边界或交付目标真正独立时才新建计划。
- 完成归档时优先保留一份可恢复的总计划。重复或仅记录局部迭代的草稿应合并后删除，避免 `completed/` 成为提交流水账。

## 写作要求

- 自包含：解释目标、相关模块、术语和关键路径，不依赖聊天记录。
- 可验证：每个里程碑都有可观察结果和具体命令。
- 可恢复：注明幂等性、失败后的安全重试方式和外部副作用。
- 面向结果：记录用户能观察到的行为，不只罗列代码文件。
- 保持更新：计划与实现不一致时，以修订计划并记录原因的方式解决。

## 模板

```markdown
# <可观察成果>

- 状态：active | blocked | completed
- 创建：YYYY-MM-DDTHH:mm:ss+08:00
- 更新：YYYY-MM-DDTHH:mm:ss+08:00
- 负责人：<姓名或角色>

## Purpose / 验收

说明用户目标、当前问题、完成后可观察到什么。

## Scope / 非目标

列出修改范围、明确不做的内容和兼容要求。

## Context / 架构与约束

说明入口、调用链、数据模型、权限、外部系统和必须遵守的不变量。

## Progress

- [ ] YYYY-MM-DD HH:mm 完成项或待办项

## Surprises & Discoveries

记录与预期不同的事实、证据和影响。

## Decision Log

- YYYY-MM-DD：决定；原因；未采用方案。

## Plan / 小步实现

按可独立验证的步骤描述修改顺序。

## Milestones

每个里程碑写明产物和验收信号。

## Concrete Steps

列出工作目录、命令和预期结果；不得包含真实凭据。

## Validation

列出静态检查、测试、构建、人工验收及跳过项。

## Runtime Observation

列出上线后日志、指标、审计、状态查询和观察窗口。

## Idempotence & Recovery

说明哪些步骤可安全重跑，失败时如何停止、恢复或回退。

## Outcomes & Retrospective

完成情况、偏差、遗留风险、后续动作，以及需要更新的长期约束。

## Artifacts & Interfaces

列出关键文件、API、SQL、配置、截图或日志证据。

## Revision History

- YYYY-MM-DD：创建计划。
```

模板中的占位符必须在执行前替换。计划不得记录密钥、生产消息正文或未脱敏日志。
