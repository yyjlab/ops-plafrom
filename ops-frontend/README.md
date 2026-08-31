# 运维平台前端

基于 Vue 2 和 Element UI 构建。开发时 API 通过 `/dev-api` 代理到 `http://127.0.0.1:9091`，生产环境由 Nginx 将 `/prod-api` 代理到后端服务。

```bash
npm install
npm run dev
npm run lint
npm run build:prod
```

页面菜单由登录用户角色控制：普通用户只显示容器模块；系统管理员显示全部模块。
