# 运维平台

面向内部研发与运维协作的管理平台。前端基于 Vue 2 + Element UI，后端基于 FastAPI；平台按本地开发和传统生产部署设计，Kubernetes 作为容器查询和应用发布的目标环境。

## 功能总览

| 功能模块 | 子模块 | 功能说明 |
| --- | --- | --- |
| 身份认证 | 登录与权限 | 本地账号密码登录；内置系统管理员、普通用户两类角色，并按菜单和接口控制权限。 |
| 应用 | 应用服务 | 维护前端、后端应用服务台账，支持管理员手工新增发布服务模板。 |
| 应用 | 发布看板 | 按服务名称展示预发、生产环境最近一次发布结果，便于查看当前发布情况。 |
| 容器 | 测试、预发、生产环境 | 分环境查询 Pod，支持按应用名称、Pod 状态筛选，并查看容器日志。 |
| 容器 | Pod 运行信息 | 展示状态、重启次数、节点、镜像、运行时长，以及 CPU/内存 Request 与 Limit；多容器 Pod 保留各容器原始资源配置。 |
| 资源 | 云服务器 | 同步并查询华为云 ECS 清单，保留资源状态与基础信息。 |
| 资源 | 闲置主机发现 | 根据 CES CPU、内存利用率识别候选闲置主机，支持确认处置与隐藏周期管理。 |
| 任务计划 | 任务管理 | 管理 Shell、Python 定时任务，支持手动执行、Cron 调度和执行参数配置。 |
| 任务计划 | 任务日志与失败通知 | 独立保存执行日志；任务失败可通过系统配置发送邮件或钉钉机器人通知。 |
| 应用发布 | 预发环境发布 | 前端、后端 Jenkins Job 按配置间隔批量触发；发布前可仅检查，也可跳过检查失败项后确认发布。 |
| 应用发布 | 生产环境发布 | 前端按间隔触发生产 Jenkins；后端从 SWR 获取最新镜像并滚动更新 Kubernetes Deployment，支持停止后续下发。 |
| 应用发布 | 发布记录与状态 | 保存发布批次、服务明细、执行日志和 Jenkins 控制台；后端发布状态可查看 Pod 明细并自动刷新。 |
| 应用工具 | MQ 消息批量投递 | 向 RabbitMQ 批量投递消息，支持自定义 Header、消息模板、逐行消息体、发送间隔及消息持久化。 |
| 系统管理 | 系统配置 | 维护 SMTP、钉钉机器人等运行配置。 |
| 系统管理 | 用户、角色、操作日志 | 管理用户和角色；操作日志只读保存，便于审计关键操作。 |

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
4. 执行 `docker compose up -d --build`。前端默认监听宿主机 `80` 端口；端口冲突时设置 `OPS_HTTP_PORT` 后启动。

生产前端由 Nginx 提供静态文件，并将 `/prod-api/` 代理到 FastAPI。首次启动时，若 `INITIAL_ADMIN_USERNAME` 尚不存在且已配置 `INITIAL_ADMIN_PASSWORD`，将创建该系统管理员。
