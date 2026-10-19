# Frontend Agent Rules

本文件适用于 `ops-frontend/`，并继承根目录 [AGENTS.md](../AGENTS.md)。修改前阅读 [ARCHITECTURE.md](ARCHITECTURE.md)。

## 实现边界

- 页面与页面级状态放在 `src/views/`，HTTP 接口统一封装在 `src/api/`。
- 所有请求经过 `src/utils/request.js`，不要在组件中硬编码主机、Token 或 `/prod-api` 地址。
- 沿用 Vue 2 Options API、Element UI、现有 Vuex 和路由权限模式；除非必要，不增加依赖或引入另一套组件体系。
- API 响应已经过请求拦截器处理，业务组件通常读取 `res.data`；修改前核对现有封装。

## 交互要求

- 写操作提供 loading、防重复点击、失败提示和明确成功反馈；生产动作使用带环境名称的确认。
- 列表具备加载、空、错误和分页状态；刷新只更新数据，不应隐式触发外部写操作。
- 状态轮询在组件销毁、弹窗关闭或批次进入终态后停止；避免重叠请求和过期响应覆盖新状态。
- 长服务名、镜像、Pod 名称和错误信息使用换行、截断或 tooltip，不能撑破容器。
- MQ 投递记录的 Header 展示保留后端返回的 JSON 原文，避免解析再序列化导致大整数精度丢失。
- 应用发布页面移动端使用服务卡片，详情与检查结果也使用卡片；执行日志保留可横向和纵向阅读的全宽代码块。
- 响应式规则限定在页面根 class 内，桌面表格和其他模块不能退化。

## 验证

最少执行：

```powershell
npm run lint
```

涉及组件、路由、样式或依赖时执行：

```powershell
npm run build:prod
```

涉及响应式布局时，至少检查窄屏和桌面视口，并验证按钮、弹窗、卡片、表格和日志无重叠或溢出。
