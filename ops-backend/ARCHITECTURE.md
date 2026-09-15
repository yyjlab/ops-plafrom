# 后端架构

## 入口与生命周期

`app/main.py` 创建 FastAPI 应用、配置 CORS 和审计中间件，并注册 `app/api/` 下的路由。lifespan 依次初始化缺失表、恢复中断的 MQ 批次并启动任务、资源、慢 SQL 和审计调度器；关闭时停止调度器。

`manage.py` 是本地启动入口。开发环境可开放 `/docs`，其他环境默认关闭接口文档。

## 分层

```text
HTTP request
  -> app/api        参数、依赖、权限、响应
  -> app/services   业务编排、外部客户端、后台流程
  -> app/models     数据库存储
  -> app/db         Engine、Session、初始化

app/core            配置、安全、依赖、时区等横切能力
app/schemas         Pydantic 输入输出模型
app/sql             完整结构与增量升级脚本
```

当前项目没有独立 repository 层。不要为了形式增加空转抽象；只有查询重复且形成稳定边界时才提取数据访问助手。

## API 领域

- `auth.py`：登录、当前用户和退出。
- `users.py`、`roles.py`、`system_config.py`、`audit.py`：系统管理。
- `k8s.py`：Pod 查询和日志读取。
- `resource.py`：云服务器、闲置主机数据和同步入口。
- `task.py`：定时任务定义、执行与日志。
- `applications.py`：服务模板、预发/生产发布、发布状态和 Jenkins 日志。
- `mq.py`：MQ 预览、批量投递、停止和批次查询。
- `slow_query.py`：LTS 慢查询聚合、同步记录、手动同步与治理状态。

## 长流程状态

发布与 MQ 投递通过持久化批次和明细表达长流程。创建接口应尽快返回，由后台执行推进状态；列表与详情读取持久化结果，刷新接口可主动同步外部状态。状态汇总必须满足：

- 逐项成功、失败、跳过和停止可区分。
- 批次完成时间只在进入终态时记录。
- 重复刷新不会改变终态或重复触发外部写操作。
- 进程中断后可恢复到可解释状态，不能把未知状态标记为成功。

## 调度与部署

三个 `BackgroundScheduler` 均使用 `Asia/Shanghai`，并在每个后端进程内启动。多副本会导致同一计划重复执行；在引入分布式锁、leader election 或独立 worker 前，生产保持单后端实例。

## 观测

请求日志至少包含 method、path、status、username、client IP 和 duration。长流程日志还应带 batch/task/item 标识和外部引用。日志中不得出现 Token、密码、云凭据、kubeconfig、MQ 消息正文或完整敏感配置。
