# 慢 SQL 治理前端 Demo

- 状态：completed
- 创建：2026-09-11T10:00:00+08:00
- 更新：2026-09-11T15:46:00+08:00
- 负责人：Codex

## Purpose / 验收

在运维平台新增一个使用模拟数据的慢 SQL 治理 Demo，帮助开发和 DBA 确认每日离线同步、实时同步、趋势、Top SQL、SQL 归类与治理状态的页面信息结构。页面必须明确标注演示数据，不访问 LTS、MySQL 或生产接口。

## Scope / 非目标

- 修改前端路由并新增独立页面。
- 提供时间范围、实例、数据库、状态和关键词筛选。
- 提供开发视角、DBA 视角、趋势图、不同排行维度和 SQL 详情。
- 非目标：后端 API、数据库表、LTS 查询、定时任务、实时同步和生产数据迁移。

## Context / 架构与约束

入口位于 `ops-frontend/src/router/index.js`，页面位于 `ops-frontend/src/views/database/SlowQueryDemo.vue`。复用 Vue 2 Options API、Element UI 与现有 ECharts 依赖。路由仅管理员可见；响应式样式限定在页面根节点。

## Progress

- [x] 2026-09-11 10:00 确认路由、页面骨架、图表依赖和权限模式。
- [x] 2026-09-11 15:38 新增页面与管理员菜单入口。
- [x] 2026-09-11 15:43 完成 ESLint 与生产构建。
- [x] 2026-09-11 15:45 完成桌面页面、趋势图与详情弹窗运行态检查；窄屏布局通过页面级响应式规则覆盖，未执行实体手机检查。

## Surprises & Discoveries

- 仓库已有 ECharts 5 和页面通用样式，无需新增依赖。

## Decision Log

- 2026-09-11：使用纯前端模拟数据；先验证产品信息结构，避免在方案未确认前引入 LTS API、存储模型和同步任务。
- 2026-09-11：页面作为管理员模块接入；慢 SQL 文本与实例信息可能具有敏感性，不能默认开放给普通用户。

## Plan / 小步实现

1. 增加数据库模块路由。
2. 实现模拟数据、筛选、趋势、排行、双视角和详情交互。
3. 执行 lint、生产构建与 diff 检查，并人工检查响应式结构。

## Milestones

- 菜单可进入 Demo，页面无外部请求。
- 切换筛选、排行和视角会即时更新结果。
- 详情能看到归一化 SQL、性能指标、最近样本和治理信息。

## Concrete Steps

工作目录：`D:\git\ops-platform\ops-frontend`

```powershell
npm run lint
npm run build:prod
```

仓库根目录：

```powershell
git diff --check
```

## Validation

检查 ESLint、生产构建、桌面表格、窄屏卡片、详情弹窗和图表 resize/dispose。

## Runtime Observation

本 Demo 无运行时外部副作用。浏览器控制台不应出现图表初始化错误；页面标题持续显示“演示数据”。

## Idempotence & Recovery

页面和路由改动可安全重建。若接入影响菜单，可回退新增路由与组件；不涉及数据库或外部系统恢复。

## Outcomes & Retrospective

- 已新增纯前端 Demo，支持 7/30 天、实例、数据库、治理状态、关键词筛选，以及三种趋势和六种排行切换。
- 已区分开发与 DBA 视角，并提供归一化 SQL、性能画像、治理建议和最近样本详情。
- Demo 不发出 API 请求；同步按钮明确反馈为模拟刷新。
- `npm run lint` 通过；`npm run build:prod` 通过，仅有仓库已有的 bundle 体积告警。
- 正式版仍需定义 LTS 查询、SQL 指纹算法、每日增量落库、实时同步限流、应用与负责人映射及数据权限。

## Artifacts & Interfaces

- `ops-frontend/src/router/index.js`
- `ops-frontend/src/views/database/SlowQueryDemo.vue`

## Revision History

- 2026-09-11：创建计划。
- 2026-09-11：完成页面、运行态检查和构建验证。
