# 建立 ops-platform Agent Harness

- 状态：completed
- 创建：2026-09-10T10:00:00+08:00
- 更新：2026-09-10T11:06:22+08:00
- 负责人：Codex

## Purpose / 验收

为仓库建立从目标与验收到约束更新的完整工作闭环。完成后，Agent 能从根目录和目标子项目获得分层规则；复杂工作有可持续更新的计划格式；验证、审查、运行观测和复盘均有可执行入口。

## Scope / 非目标

范围包括根与前后端的 `AGENTS.md`、架构文档、ExecPlan 规范，以及约束、编码、审查、验证、反馈和运行手册。不修改业务代码、依赖、数据库、配置和部署状态，不复制参考仓库的业务规则。

## Context / 架构与约束

参考 `D:/git/wfq-open-platform` 的 Harness 组织方式，结合本仓库 Vue 2 + FastAPI、进程内调度、Jenkins/Kubernetes/MQ/华为云集成及现有 README 定制。任何验证不得触发真实外部写操作。

## Progress

- [x] 2026-09-10 核对仓库结构、入口、技术栈和已有规则。
- [x] 2026-09-10 建立根层工作契约与 ExecPlan 规范。
- [x] 2026-09-10 建立前后端分层规则与架构说明。
- [x] 2026-09-10 建立约束、编码、审查、验证、反馈和运行手册。
- [x] 2026-09-10 建立 ADR 与 PR 验收模板。
- [x] 2026-09-10 执行链接、路径、内容和工作区检查。
- [x] 2026-09-10 填写结果与复盘并归档计划。

## Surprises & Discoveries

- 当前后端存在三个随 Web 进程启动的 APScheduler，单实例约束需要同时进入架构、约束和运行手册。
- Git 在沙箱用户下报告目录所有权不一致，验证命令使用单次 `safe.directory` 参数，未修改用户全局 Git 配置。
- 现有 `CLAUDE.md` 复制了较旧的项目说明，长期会与 README 和代码漂移，因此调整为指向统一事实来源的兼容入口。

## Decision Log

- 2026-09-10：采用根规则 + 前后端局部规则 + 专题手册的分层结构，避免单个 `AGENTS.md` 过长且缺少模块上下文。
- 2026-09-10：保留现有 README 作为用户与部署入口，Harness 文档只链接它，不重复整份功能说明。
- 2026-09-10：保留 `CLAUDE.md` 文件名作为兼容入口，但不复制规则正文。
- 2026-09-10：用 ExecPlan 记录任务内决定，用 ADR 记录跨任务长期架构决定，并用 PR 模板承接验收证据。

## Plan / 小步实现

1. 固化仓库级安全边界、工作闭环和完成定义。
2. 为前后端描述本地架构、实现边界和最低验证。
3. 将长期不变量映射为保护措施和证据。
4. 提供审查、验证、运行观测、决策与复盘入口。
5. 静态验证文档并归档本计划。

## Milestones

- M1：根目录可发现完整 Harness 入口，已完成。
- M2：进入前端或后端时能读取针对性规则，已完成。
- M3：所有文档链接有效，命令与仓库脚本一致，无业务代码变更，已完成。

## Concrete Steps

在仓库根目录检查全部新增 Markdown 文件、相对链接、尾随空白和 Git 状态；抽样对照 `app/main.py`、API/service 目录和前端 `package.json`。

## Validation

- 21 个 Harness Markdown 文件完成相对链接和目标路径检查。
- 全部目标 Markdown 完成尾随空白扫描。
- `git -c safe.directory=D:/git/ops-platform diff --check` 通过。
- 抽样核对后端路由、service、scheduler 与前端 npm scripts，文档命令和模块名称一致。
- 未运行 Python 编译、前端 lint 或 build：本次没有业务源码、依赖、配置或构建变更。

## Runtime Observation

本次仅增加开发治理文档，无运行时行为、日志、指标、数据库或部署变化。后续实际业务变更应按运行手册定义观测证据。

## Idempotence & Recovery

全部为 Markdown 文件，可重复审阅和修改。若规则不适用，可通过补丁修订或删除对应新增文件；无需数据库或服务回退。

## Outcomes & Retrospective

仓库现已具备目标/验收、决策、架构与约束、小步实施、风险分级验证、运行观测、复盘和约束更新的闭环。相比只增加根 `AGENTS.md`，分层规则降低了上下文噪声；ADR 和 PR 模板把长期决定及交付证据接入日常流程。后续价值取决于复杂任务是否真实维护 ExecPlan，以及事故后是否把发现写回约束。

## Artifacts & Interfaces

根层 `AGENTS.md`、`PLANS.md`、`ARCHITECTURE.md`；前后端局部规则与架构；`docs/` 下约束、编码、审查、验证、反馈、运行、ADR 和 ExecPlan；`.github/pull_request_template.md`；`CLAUDE.md` 兼容入口。

## Revision History

- 2026-09-10T10:00:00+08:00：创建并记录首轮实现。
- 2026-09-10T11:06:22+08:00：完成静态验证、补充 ADR/PR 接口并归档。
