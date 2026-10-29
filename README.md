# 运维平台

面向研发与运维团队的内部管理平台，用于统一管理应用服务、Kubernetes Pod、华为云资源、RDS 慢 SQL、任务计划、预发/生产发布，以及 RabbitMQ 消息批量投递。

前端基于 Vue 2 + Element UI，后端基于 FastAPI。平台使用 MySQL 持久化业务数据；Jenkins、Kubernetes、华为云和 RabbitMQ 均为外部系统，通过环境变量注入连接配置和凭据。

## 系统说明

平台将日常运维动作集中到一个带审计和权限控制的界面中：

- 发布：预发环境通过 Jenkins 批量触发前后端 Job；生产前端通过 Jenkins 发布，生产后端从华为云 SWR 获取镜像并滚动更新 Kubernetes Deployment。
- 运行状态：按测试、预发、生产环境查看 Pod 状态、资源 Request/Limit、运行时长和容器日志；后端发布状态可关联最近发布批次与 Pod 明细。
- 资源：同步华为云 ECS 清单和 CES 近 30 天聚合指标，辅助识别低利用率主机。
- 数据库：每天从华为云 LTS 同步 RDS 慢查询，按脱敏 SQL 指纹展示近 1/7/30 天趋势、排行、明细和治理记录；近 1 天指北京时间昨日完整自然日。
- 自动化：维护 Shell/Python 定时任务、执行日志和失败通知；内置资源同步与审计日志清理调度。
- 工具：按行生成 RabbitMQ 消息，支持 Header、模板、发送间隔、持久化和投递记录。

平台预置两种角色：

| 角色 | 权限范围 |
| --- | --- |
| `system_admin` | 全部功能，包括发布、资源、任务、系统配置、用户与角色管理。 |
| `normal_user` | 应用服务台账、发布看板、容器环境与 Pod 日志查询，以及慢 SQL 查看和治理维护。 |

首次启动时，如 `INITIAL_ADMIN_USERNAME` 尚不存在且配置了 `INITIAL_ADMIN_PASSWORD`，后端会创建首个系统管理员。

## 功能总览

| 功能模块 | 子模块 | 主要能力 |
| --- | --- | --- |
| 身份认证 | 登录与角色 | 本地账号密码与钉钉扫码登录、JWT 鉴权、菜单与接口角色控制。 |
| 应用 | 应用服务 | 维护服务台账、代码地址、负责人、项目组与 Jenkins 地址。 |
| 应用 | 发布看板 | 按服务显示最近一次预发/生产发布结果。 |
| 容器 | Pod 查询 | 查询测试、预发、生产 Pod；支持应用名和状态筛选。 |
| 容器 | Pod 明细与日志 | 查看状态、重启次数、节点、镜像、运行时长、CPU/内存 Request/Limit，以及多容器日志。 |
| 容器 | 生产工作负载管理 | 仅系统管理员可管理生产 `default` 命名空间的单个 Deployment，支持滚动更新、按容器选择 SWR 历史版本、扩缩容、就绪等待与操作记录。 |
| 资源 | 云服务器 | 同步与查询华为云 ECS 资源清单。 |
| 资源 | 闲置主机发现 | 依据近 30 天 CPU、内存平均利用率识别候选闲置主机，支持确认与 30 天隐藏周期。 |
| 数据库 | 慢 SQL 治理 | LTS 每日/管理员手动同步、SQL 指纹归类、趋势与 Top 排行、性能明细、最近原始 SQL 定位样本复制、项目组/负责人协作和治理成效。 |
| 任务计划 | 任务管理 | 管理 Shell/Python 脚本、Cron、手动执行、超时和失败通知。 |
| 应用发布 | 预发发布 | 发布前检查、按间隔触发 Jenkins Job、批次/明细/控制台日志、可跳过检查失败项。 |
| 应用发布 | 生产发布 | 前端 Jenkins 同批次支持默认同步预发与个别服务按分支编译，未改造 Job 沿用原逻辑；后端 SWR 最新镜像发布、Kubernetes 滚动等待、停止后续下发。 |
| 应用发布 | 后端发布状态 | 查询最近发布服务的 Deployment/Pod 健康状态、运行时长和日志。 |
| 应用工具 | MQ 消息批量投递 | RabbitMQ Header、原样 JSON/模板消息、逐行投递、持久化、发送间隔和记录查询。 |
| 系统管理 | 系统配置与审计 | SMTP、钉钉等运行配置；用户、角色、操作日志与保留期清理。 |

## 重要边界

1. **仅限内部受控环境。** 平台可读取生产 Pod 日志、调用 Jenkins、更新生产 Deployment、发送 RabbitMQ 消息。必须经由受限网络访问，并为系统管理员分配最小必要权限。
2. **凭据只能通过环境变量或密钥管理注入。** 不要提交 `.env.dev`、`.env.prod`、kubeconfig、Jenkins Token、华为云 AK/SK、RabbitMQ 密码或数据库密码。
3. **MySQL 是唯一业务数据源。** 用户、发布批次、任务、资源、慢 SQL 指纹与事件、消息投递和审计日志均保存在同一个 MySQL 数据库。部署前应完成备份与恢复演练。
4. **生产后端发布没有自动回滚。** 平台会记录发布前镜像，并等待 Kubernetes Deployment 与新 Pod 就绪；发布失败需根据批次记录人工处理或回滚。
5. **MQ 投递成功仅表示请求已被 RabbitMQ 接收并路由。** 不代表消费者已成功处理业务消息。消息内容、Exchange、Routing Key 和 Header 必须由业务方确认。
6. **内置调度要求后端单实例运行。** 后端进程内运行 APScheduler，负责任务计划、华为云同步和审计清理。生产环境默认只能运行一个 `backend` 副本；若要多副本部署，需先引入分布式锁或独立调度器。
7. **当前 Kubernetes 查询使用配置的 kubeconfig，默认命名空间为 `default`。** 生产后端镜像发布命名空间由 `K8S_PROD_NAMESPACE` 控制；变更命名空间前需同步核对 Jenkins Job、Deployment 名称和权限。

## 代码结构

```text
ops-platform/
├── AGENTS.md                       # 开发协作规则、安全边界和完成定义
├── CLAUDE.md                       # Claude Code 对 AGENTS.md 的原生导入入口
├── ARCHITECTURE.md                 # 系统架构与关键工作流
├── PLANS.md                        # 复杂任务 ExecPlan 规范
├── docs/                           # 约束、验证、审查、运行手册和决策记录
├── docker-compose.yml              # 生产 Compose：backend + frontend
├── docker-compose.dev.yml          # 本地开发 Compose
├── kubeconfig/                     # 本地或部署时挂载的 kubeconfig（不提交）
├── ops-backend/
│   ├── app/
│   │   ├── api/                    # FastAPI 路由：认证、发布、容器、资源、任务、MQ 等
│   │   ├── core/                   # 配置、鉴权、时区等基础能力
│   │   ├── db/                     # 数据库初始化和会话
│   │   ├── models/                 # SQLAlchemy 模型
│   │   ├── schemas/                # 请求/响应数据模型
│   │   ├── services/               # Jenkins、K8s、华为云、MQ、任务等领域服务
│   │   └── sql/                    # 新环境建表和已有环境升级 SQL
│   ├── .env.dev.example            # 开发环境变量模板
│   ├── .env.prod.example           # 生产环境变量模板
│   ├── manage.py                   # 本地 FastAPI 启动入口
│   └── requirements.txt
└── ops-frontend/
    ├── src/api/                    # 后端 API 封装
    ├── src/views/                  # 应用、容器、资源、任务、发布、系统管理页面
    ├── src/router/                 # 菜单和角色路由
    ├── nginx.conf                  # 生产 API 反向代理和 Vue History 回退
    ├── Dockerfile                  # Node 构建 + Nginx 静态站点镜像
    └── package.json
```

## 开发协作与工程规范

本仓库的开发协作规则以 `AGENTS.md` 为入口，采用 `目标/验收 → 决策 → 架构与约束 → 小步实现 → 验证 → 运行观测 → 复盘 → 更新约束` 的工程工作闭环，用验收条件、验证证据和运行反馈追踪每项工作的结果。开始修改前先阅读根目录规则，再读取目标子项目中距离代码最近的 `AGENTS.md` 和 `ARCHITECTURE.md`。

| 文档 | 用途 |
| --- | --- |
| [AGENTS.md](AGENTS.md) | 仓库级开发协作规则、高风险边界和完成定义。 |
| [CLAUDE.md](CLAUDE.md) | Claude Code 兼容入口，通过原生导入复用 `AGENTS.md` 中的工程约束。 |
| [ARCHITECTURE.md](ARCHITECTURE.md) | 系统上下文、模块边界、关键数据流和部署约束。 |
| [PLANS.md](PLANS.md) | 复杂或高风险任务的 ExecPlan 格式与维护规范。 |
| [docs/constraints.md](docs/constraints.md) | 长期不变量、保护措施及对应验证证据。 |
| [docs/verification-guide.md](docs/verification-guide.md) | 按风险选择静态检查、测试、构建和人工验收。 |
| [docs/code-review.md](docs/code-review.md) | Review 严重度、检查顺序和发布专项检查。 |
| [docs/operations-runbook.md](docs/operations-runbook.md) | 上线后的观测、故障定位、停止与恢复边界。 |
| [docs/decisions/README.md](docs/decisions/README.md) | 跨任务长期架构决策的 ADR 记录方式。 |

简单局部改动的需求、关键决策、验证证据和上线观察点保留在对话、提交说明或最接近模块的既有文档中。复杂或高风险任务使用 `docs/exec-plans/` 下的 ExecPlan，持续记录目标、上下文、里程碑、进度、发现、决策、验证和复盘；同一任务持续更新同一份计划，避免按提交堆积过程文档。完成后由用户决定是否保留或归档。

## 技术栈

| 分类 | 技术 |
| --- | --- |
| 前端 | Vue 2.7、Vue Router、Vuex、Element UI、Axios、ECharts、Webpack（Vue CLI 4） |
| 后端 | Python 3.12、FastAPI、Uvicorn、Pydantic Settings、SQLAlchemy 2 |
| 数据库 | MySQL 8、PyMySQL |
| 调度 | APScheduler |
| 容器与发布 | Docker Compose、Nginx、Kubernetes Python Client、Jenkins REST API |
| 云与消息 | 华为云 ECS/CES/SWR/LTS SDK、RabbitMQ Management API |

## 配置说明

后端根据 `APP_ENV` 读取 `ops-backend/.env.dev` 或 `ops-backend/.env.prod`；Docker Compose 会把根目录 `.env.prod` 中的值注入生产后端容器。

| 配置组 | 关键变量 | 用途 |
| --- | --- | --- |
| 数据库 | `DB_HOST`、`DB_PORT`、`DB_USER`、`DB_PASSWORD`、`DB_NAME` | 平台唯一业务库。 |
| 认证 | `SECRET_KEY`、`TOKEN_EXPIRE_SECONDS`、`INITIAL_ADMIN_*` | JWT 签名和首次管理员初始化。 |
| Kubernetes | `K8S_KUBECONFIG_TEST/PRE/PROD`、`K8S_PROD_NAMESPACE`、`K8S_WORKLOAD_*` | 各环境 Pod 查询、生产后端发布与受限工作负载操作。 |
| Jenkins | `JENKINS_PRE_*`、`JENKINS_PROD_*` | 预发/生产 Jenkins 调用与下发间隔。 |
| SWR | `HUAWEI_SWR_*` | 生产后端从 SWR 查询最新镜像 Tag。 |
| 华为云资源 | `HUAWEI_ECS_*`、`HUAWEI_IDLE_*` | ECS 清单、CES 指标与闲置识别。 |
| LTS 慢 SQL | `HUAWEI_LTS_*`、`SLOW_QUERY_*` | RDS 慢日志同步、分页、超时和 30 天保留。AK/SK 复用 `HUAWEI_ECS_AK/SK`。 |
| RabbitMQ | `RABBITMQ_*`、`MQ_PUBLISH_RETENTION_DAYS` | MQ 消息批量投递。 |
| 审计 | `OPERATION_LOG_*` | 操作日志自动清理。 |

可参考 [ops-backend/.env.dev.example](ops-backend/.env.dev.example) 和 [ops-backend/.env.prod.example](ops-backend/.env.prod.example)。

## 快速开始

### 前置条件

- MySQL 8，已创建业务数据库，例如 `ops`。
- Python 3.12 和 Node.js 16，或使用 Docker Compose。
- 需要相应功能时，准备 Jenkins、Kubernetes、华为云、RabbitMQ 的网络连通性和最小权限凭据。

### 本地开发

1. 准备环境变量与数据库。

   ```powershell
   Copy-Item ops-backend/.env.dev.example ops-backend/.env.dev
   mysql -u root -p -e "CREATE DATABASE IF NOT EXISTS ops DEFAULT CHARACTER SET utf8mb4;"
   Get-Content -Raw ops-backend/app/sql/001_init_schema.sql | mysql -u root -p ops
   ```

   填写 `ops-backend/.env.dev` 中的 MySQL、`SECRET_KEY` 和初始管理员密码。暂不使用的外部集成功能可保留为空，但进入对应页面或发起对应操作时会提示配置缺失。

2. 启动后端。

   ```powershell
   cd ops-backend
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   $env:RELOAD = "true"
   python manage.py
   ```

   后端地址为 `http://localhost:9091`，开发文档为 `http://localhost:9091/docs`。

3. 启动前端。

   ```powershell
   cd ops-frontend
   npm install
   npm run dev
   ```

   浏览器访问 `http://localhost:9090`。开发前端会把 `/dev-api/` 代理到 `http://127.0.0.1:9091/`。

4. 运行检查。

   ```powershell
   cd ops-backend
   python -m compileall app
   cd ../ops-frontend
   npm run lint
   ```

### 使用 Docker Compose 本地开发

`docker-compose.dev.yml` 不创建 MySQL，仍需先准备可访问的 MySQL 并填写 `ops-backend/.env.dev`。

```powershell
Copy-Item ops-backend/.env.dev.example ops-backend/.env.dev
docker compose -f docker-compose.dev.yml up --build
```

开发容器会将本地后端源码挂载到 `/app`，前端容器执行 `npm install && npm run dev`。停止服务使用 `docker compose -f docker-compose.dev.yml down`。

## 生产部署

### 1. 准备数据库和升级脚本

新环境在 MySQL 8 中创建数据库后，执行：

```powershell
Get-Content -Raw ops-backend/app/sql/001_init_schema.sql | mysql -u ops_user -p ops
```

已有环境不要重复执行全量建表脚本或直接改表结构。按版本、经审核后执行 `ops-backend/app/sql/` 下对应的增量 SQL，例如：

```powershell
Get-Content -Raw ops-backend/app/sql/002_release_item_jenkins_build_fields.sql | mysql -u ops_user -p ops
Get-Content -Raw ops-backend/app/sql/006_slow_query.sql | mysql -u ops_user -p ops
Get-Content -Raw ops-backend/app/sql/007_slow_query_governance_time.sql | mysql -u ops_user -p ops
Get-Content -Raw ops-backend/app/sql/008_slow_query_governance_history.sql | mysql -u ops_user -p ops
Get-Content -Raw ops-backend/app/sql/009_slow_query_project_group.sql | mysql -u ops_user -p ops
```

`007`、`009` 与 `002` 一样是一次性 `ALTER TABLE`。只执行目标库尚未应用的脚本；执行前检查目标列和索引，执行后核对结构，不要重复运行。`009` 分别修改两张表：若中途失败，先检查两张表的实际结构，再单独处理未完成的部分，不要重跑整个文件。历史治理时间保持 `NULL`、历史项目组保持空值，不凭其他字段猜测回填。

生产前端发布模式新增的 `release_item.frontend_publish_mode` 已由上线方手工升级，因此一次性脚本未保留在仓库。其他已有环境部署新版后端前需先核对该列；若缺失，应参照 `001_init_schema.sql` 中的字段定义生成并审核升级 SQL，不要重跑完整初始化脚本。

后端启动时只会创建缺失表，不会自动执行 `ALTER TABLE`、删除列、索引或历史数据。

### 2. 准备生产配置与 kubeconfig

生产 Compose 的 `backend` 服务读取仓库根目录的 `.env.prod`：

```powershell
Copy-Item ops-backend/.env.prod.example .env.prod
```

填写数据库、`SECRET_KEY`、管理员、Jenkins、SWR、华为云和 RabbitMQ 配置。生产凭据应由密钥管理系统或部署环境变量注入；不要将 `.env.prod` 提交到仓库。

准备 kubeconfig，例如：

```text
kubeconfig/
├── test.yaml
├── pre.yaml
└── prod.yaml
```

`.env.prod` 中使用容器内路径：

```dotenv
K8S_KUBECONFIG_TEST=/etc/kubeconfig/test.yaml
K8S_KUBECONFIG_PRE=/etc/kubeconfig/pre.yaml
K8S_KUBECONFIG_PROD=/etc/kubeconfig/prod.yaml
```

默认将仓库的 `./kubeconfig` 只读挂载到 `/etc/kubeconfig`。若 kubeconfig 位于其他目录，需在执行 Compose 前设置宿主机环境变量：

```powershell
$env:KUBECONFIG_DIR = "D:\secure\ops-kubeconfig"
```

### 3. 启动与验证

```powershell
docker compose up -d --build
docker compose ps
docker compose logs -f backend
```

默认访问地址为 `http://<host>:9090`：生产 Compose 将前端 Nginx 的容器 `80` 端口映射为宿主机 `9090`。Nginx 将 `/prod-api/` 代理到后端容器的 `9091` 端口。

可使用以下健康检查验证：

```powershell
Invoke-WebRequest http://localhost:9090/prod-api/health
```

停止服务：

```powershell
docker compose down
```

常规更新：

```powershell
docker compose up -d --build
docker compose logs --tail=200 backend frontend
```

## 运行维护

- 每日 `01:00`（Asia/Shanghai）同步华为云 ECS 清单；每日 `02:00` 固定采集闲置主机监控数据；启用后每日 `04:00` 同步前一个北京时间自然日的 LTS 慢查询。
- 慢 SQL 原始事件、每个指纹的一条最近原始 SQL 定位样本和同步记录保留 30 天；定位样本按 UTF-8 最多 64 KB，详情页可直接复制。治理操作、被治理的 SQL 指纹和成效快照长期保留，供季度或年度复盘。手动同步默认补拉最近 3 小时，重叠窗口按 LTS 日志事件去重；数据库默认每 500 条提交一次，失败后可安全重试补齐。
- 每日 `03:30` 按 `OPERATION_LOG_RETENTION_DAYS` 清理过期操作日志。
- 闲置主机“最后采集时间”表示 CES 指标采集批次的启动时间；手工点击“同步监控数据”会额外更新该时间，但不会影响次日 `02:00` 的定时采集。
- 发布记录在运行中每 30 秒同步并刷新 Jenkins 状态；详情页可查看 Jenkins 控制台和批次执行日志。
- 生产后端发布完成前会等待 Deployment 版本、镜像和 Pod 就绪状态满足条件；超时由 `K8S_PROD_ROLLOUT_TIMEOUT_SECONDS` 控制。
- “生产工作负载管理 / 切换版本”复用 `HUAWEI_SWR_*` 配置，必须显式配置 `K8S_KUBECONFIG_PROD`，不会回退使用默认集群。只读取所选容器在已配置 registry/namespace 下的仓库；SWR 账号需有版本列表和版本详情读取权限。下拉框按更新时间倒序展示，每页 50 条，可搜索和加载更多。
- 切换版本可选择旧 Tag 进行人工回滚；核对工作负载与目标版本、填写原因并点击确认后只修改所选容器镜像，目标同时固定 Tag 和 digest。默认观察 180 秒，配置为 `K8S_WORKLOAD_OPERATION_TIMEOUT_SECONDS`；超时不代表 Kubernetes 更新已停止，平台不自动恢复旧镜像。

## 安全检查清单

- 使用至少 32 字节随机 `SECRET_KEY`，例如 `openssl rand -hex 32`。
- Jenkins、Kubernetes、华为云和 RabbitMQ 账号均使用最小权限账号。
- 生产 kubeconfig 只授予所需命名空间的读取权限，以及生产后端发布所需 Deployment 更新权限。
- 在反向代理、VPN 或访问控制层限制平台入口，并定期审查系统管理员账号和操作日志。
- 数据库、`kubeconfig`、`.env.prod` 与发布记录应纳入备份策略；测试恢复流程后再执行高风险发布。
