# 运维平台

Vue2 + Element UI 前端与 FastAPI 后端组成的内部运维平台。平台本身按本地开发和传统生产部署设计，Kubernetes 仅作为容器查询和应用发布的目标环境。

## 功能

- 容器：测试、预发、生产三个独立页面，支持按命名空间、应用名和 Pod 状态筛选。
- 资源：云服务器清单、闲置主机发现及处置；资源数据与核心数据共用 `ops` 数据库。
- 任务计划：任务管理、定时/手动执行和独立任务日志。
- 应用发布：预发、生产发布，独立保存发布记录与执行输出。
- 系统管理：用户、角色和不可修改的操作日志。

权限初始化为 `system_admin`（系统管理员）和 `normal_user`（普通用户）。普通用户可查看容器模块、查看发布看板，并新增和维护应用服务台账；应用发布、后端发布状态、资源、任务计划及系统管理仅系统管理员可用。

## 本地开发

1. 复制 `ops-backend/.env.dev.example` 为 `ops-backend/.env.dev`，填写 MySQL、初始管理员、kubeconfig 和发布命令。真实密码不应提交到 Git。
2. 后端：进入 `ops-backend`，安装 `requirements.txt` 后执行 `python3 manage.py`。
3. 前端：进入 `ops-frontend`，执行 `npm install`，再执行 `npm run dev`。
4. 浏览器访问 `http://localhost:9090`。后端开发文档为 `http://localhost:9091/docs`。

开发环境可用 `docker compose -f docker-compose.dev.yml up --build` 启动前后端。该配置使用本地 `.env.dev` 中指向的 MySQL 8，不会创建或覆盖数据库容器。

## 生产部署

1. 复制 `ops-backend/.env.prod.example` 为 `ops-backend/.env.prod`，填写外置 MySQL、Jenkins、华为云及初始管理员变量；Compose 不会创建 MySQL 容器。
2. 创建 `kubeconfig` 目录，将需要访问的集群配置放入其中，例如 `kubeconfig/pre.yaml`、`kubeconfig/prod.yaml`；`.env.prod` 内使用容器路径 `/etc/kubeconfig/pre.yaml`、`/etc/kubeconfig/prod.yaml`。如配置文件位于其他目录，启动前设置 `KUBECONFIG_DIR` 为该目录的绝对路径。
3. 新建数据库建议手工执行 `ops-backend/app/sql/001_init_schema.sql` 创建表结构；后端启动也会仅创建缺失表，不会修改或删除已有表字段、索引和数据。已有数据库的后续变更使用经审核的独立 SQL 手工执行。
4. 已有数据库升级发布看板批次号前，先执行 `ops-backend/app/sql/003_release_batch_display_number.sql`，再部署后端镜像。
4. 执行 `docker compose up -d --build`。前端默认监听宿主机 `80` 端口；端口冲突时设置 `OPS_HTTP_PORT` 后启动。

生产前端由 Nginx 提供静态文件，并将 `/prod-api/` 代理到 FastAPI。首次启动时，若 `INITIAL_ADMIN_USERNAME` 尚不存在且已配置 `INITIAL_ADMIN_PASSWORD`，将创建该系统管理员。
