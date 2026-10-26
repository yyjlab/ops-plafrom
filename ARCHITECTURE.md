# 系统架构

本文描述 `ops-platform` 的稳定边界与主要数据流。具体使用和部署参数见 [README.md](README.md)，不可破坏的不变量见 [docs/constraints.md](docs/constraints.md)。

## 系统上下文

```text
Browser
  -> Nginx / Vue SPA (ops-frontend)
      -> /dev-api 或 /prod-api
          -> FastAPI (ops-backend)
              -> MySQL
              -> Jenkins
              -> Kubernetes API
              -> Huawei Cloud ECS / CES / SWR
              -> Huawei Cloud LTS (RDS slow logs)
              -> RabbitMQ
```

前端提供操作界面和状态展示，不是权限边界。后端负责认证授权、输入校验、业务编排、状态持久化、审计和外部系统访问。

## 代码边界

- `ops-frontend/src/views/`：页面和交互状态。
- `ops-frontend/src/api/`：按领域封装 HTTP 接口。
- `ops-frontend/src/utils/request.js`：统一鉴权、错误和响应处理。
- `ops-backend/app/api/`：FastAPI 路由、依赖和响应适配。
- `ops-backend/app/services/`：发布、Kubernetes、资源、MQ、通知和调度逻辑。
- `ops-backend/app/schemas/`：请求与响应数据模型。
- `ops-backend/app/models/`：SQLAlchemy 持久化模型。
- `ops-backend/app/db/`：数据库连接与初始化。
- `ops-backend/app/sql/`：新环境完整结构和已有环境增量 SQL。

更细的模块说明见 [ops-frontend/ARCHITECTURE.md](ops-frontend/ARCHITECTURE.md) 与 [ops-backend/ARCHITECTURE.md](ops-backend/ARCHITECTURE.md)。

## 关键工作流

### 认证与审计

浏览器携带平台 Token；本地账号密码或钉钉扫码授权均换取平台 Token，后端依赖解析用户并执行角色校验。钉钉首次扫码会创建启用的普通用户，后续按钉钉唯一标识关联；禁用账号不可借此重新启用。HTTP 中间件在业务响应完成后写入操作日志，记录用户、模块、路径、状态码、客户端 IP 和耗时。审计写入失败会记录后端错误，但不会覆盖原业务响应。

### 应用发布

预发和生产发布由发布模板、发布前检查、批次和明细组成。后端负责触发 Jenkins、轮询构建结果；生产后端镜像发布还会调用 Kubernetes 并观察滚动发布状态。批次状态必须由所有明细的终态汇总，查看日志只能刷新状态，不能凭查看动作直接判定成功。

### 容器观测

后端使用环境对应的 Kubernetes 配置读取 Pod、资源配置和日志。查询与日志读取是只读操作；发布、删除 Pod 和回滚属于独立的高风险写操作。

### 生产工作负载管理

`容器 / 工作负载管理` 仅向 `system_admin` 开放，后端固定使用生产 Kubernetes 客户端和 `default` 命名空间。每次请求只能操作一个已存在的 Deployment；滚动更新通过更新该 Deployment 的 Pod 模板注解触发，扩缩容只更新目标副本数。操作先持久化为记录，再在后台等待 generation、期望副本、就绪副本、可用副本和 Pod 状态共同满足完成条件。后端重启期间未能确认结果的记录标记为 `interrupted`，不得推断为成功。

“切换版本”从所选容器镜像解析 SWR 仓库，使用独立的只读版本服务分页查询 Tag 与 digest。服务端按确认时的 Deployment UID/resourceVersion、容器及旧镜像校验，JSON Patch 原子测试后只替换该容器的 image；目标为用户选择的 Tag@digest，不重新选择最新 Tag。后台在写入前重查所选 Tag 的 digest，等待目标容器镜像与 Pod 就绪；超时进入明确失败/未确认状态，不自动重试写操作。切换前后镜像、容器、原因和操作人存于原工作负载记录表。

### 定时任务与资源同步

FastAPI lifespan 启动任务、资源、慢 SQL 和审计四个进程内调度器。同步默认在 Asia/Shanghai 时区运行：ECS 清单每日 01:00，闲置主机数据每日 02:00；启用后，LTS 慢查询在每日 04:00 拉取前一个北京时间自然日。慢 SQL 调度器还会按慢 SQL 治理页面配置的每周日期和时间（默认周一 10:00）向指定邮箱发送项目组治理分布。审计清理默认每日 03:30，MQ 批次清理默认每日 03:40。调度器与 Web 进程同生共死，因此生产后端默认只能运行一个副本。

### 慢 SQL 治理

采集入口在去除 SQL 注释前跳过明确带 gh-ost 标记的锁表语句，普通锁表仍正常入库。历史事件不含逐条来源分类，最近定位样本仅供定位，不能作为隐藏整个指纹及其统计、治理历史或导出的依据；来源不明的历史锁表保守保留。

慢 SQL 页面只查询本地 MySQL，不直接访问 LTS。后台同步使用 LTS UTC 毫秒时间窗口和 `line_num` 分页，解析 RDS 结构化日志后先移除 SQL 字面量，再以实例、数据库和 SQL 模板生成指纹。应用服务可维护唯一的关联数据库名单；同步仅为新指纹及没有人工治理痕迹的待认领指纹自动补齐项目组，不自动归属负责人。每个指纹还保留一条最近的原始 SQL 定位样本，样本按 UTF-8 限制为 64 KB，保存来源日志流和截断状态；样本仅用于详情页复制，30 天后随原始明细窗口清空。事件按来源键幂等写入并保留 30 天；治理操作及整改前后成效快照写入独立历史表长期保留，被治理的指纹不会作为孤立数据清理。当前项目组与负责人保存在指纹，解决时的归属冻结到治理历史，支持按项目组或负责人复盘且不被后续修改覆盖。数据库默认每 500 条提交一次，失败时保留已完成批次并记录失败终态，相同窗口重试会自动去重补齐。`normal_user` 与 `system_admin` 均可查询、复制定位样本并维护治理记录，只有 `system_admin` 可发起 LTS 手动同步。

### MQ 批量投递

批次与逐条结果先持久化，再由后台流程按间隔发送。停止操作只阻止尚未下发的消息；已发布到 RabbitMQ 的消息不可由平台撤回。平台不自动重试失败消息，也不能把 broker 接收等同于消费者业务成功。

## 数据与状态

- MySQL 是平台配置、批次、任务、审计和同步快照的事实来源。
- Jenkins、Kubernetes、华为云和 RabbitMQ 是外部实时状态来源；平台缓存必须保留采集时间和来源语义。
- 时间在后端按 `Asia/Shanghai` 处理，API 输出格式保持一致。
- 批次和任务采用明确的进行中与终态；终态不可因普通刷新回退到进行中。

## 部署约束

- 本地使用 `docker-compose.dev.yml` 或分别启动前后端。
- 生产式部署使用根目录 `docker-compose.yml`；Nginx 对外提供 SPA 与 API 代理。
- `/health` 只说明 FastAPI 进程可响应，不证明 MySQL 和所有外部系统均可用。
- 生产配置由环境变量或受控系统配置提供，不能提交真实凭据。

## 扩展原则

新增能力时优先沿现有领域增加 `view -> api wrapper -> FastAPI route -> service -> model/external client` 的闭环。跨领域共享代码只放真正稳定的协议、时间、鉴权和基础设施能力；不要让页面直接拼接后端地址，也不要让路由层承载长流程编排。
