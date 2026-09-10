# 前端架构

## 数据流

```text
main.js
  -> router / permission.js
  -> layout + views
  -> src/api domain modules
  -> src/utils/request.js
  -> /dev-api 或 /prod-api
```

Vuex 保存登录用户和全局状态；路由元数据与 `permission.js` 控制导航体验，但真正权限由后端依赖保证。

## 目录职责

- `src/views/`：按功能模块组织页面。
- `src/api/`：请求路径与参数封装。
- `src/components/`：跨页面复用组件。
- `src/router/`：路由、菜单和角色元数据。
- `src/store/`：跨页面状态。
- `src/utils/request.js`：基础 URL、Token、业务码和错误处理。
- `src/styles/`：全局设计基础；业务响应式规则优先留在页面 scoped 样式或专用 class。

## 页面状态

页面应显式区分初始、加载、成功为空、成功有数据和失败。长流程页面还区分触发中、运行中、已停止和终态；定时刷新只同步状态，并在离开页面后释放 timer。

## 应用发布响应式边界

预发和生产发布在桌面保持高密度表格；窄屏将发布记录、检查结果和服务详情转换为卡片。前端发布突出分支，后端发布突出命名空间。日志区域不改成卡片，保持全宽等宽文本与滚动能力。

## API 地址

开发使用 `/dev-api`，生产使用 `/prod-api`，由环境配置和 Nginx 代理解析。页面与 API 模块都不得写死后端主机。
