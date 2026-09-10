# Backend Agent Rules

本文件适用于 `ops-backend/`，并继承根目录 [AGENTS.md](../AGENTS.md)。修改前阅读 [ARCHITECTURE.md](ARCHITECTURE.md)。

## 实现边界

- 路由放在 `app/api/`：解析输入、注入依赖、选择权限、调用服务并转换响应。
- 领域和外部系统逻辑放在 `app/services/`，不要继续膨胀路由函数。
- 请求模型放在 `app/schemas/`，持久化模型放在 `app/models/`。
- 沿用 `ApiResponse.ok(...)` 与 `ApiResponse.error(...)`；不要为单个接口发明新的响应外壳。
- 复用 `get_db`、`get_current_user`、`require_system_admin`。写操作和敏感读操作必须由后端鉴权。

## 数据与并发

- 数据库事务应覆盖一个清晰业务单元；失败时回滚，会话始终关闭。
- 后台线程不得复用请求作用域 Session；线程内创建并关闭自己的 Session。
- 批次/任务终态更新要防止旧轮询结果覆盖新状态，并保存完成时间与逐项结果。
- 外部调用设置超时，区分连接失败、远端失败、超时和业务拒绝。
- 非幂等写操作默认不重试。需要重试时先定义幂等键、次数、退避和重复执行证据。
- 时间使用 `app.core.timezone` 中的能力，不混用本地时间、UTC naive datetime 和手写固定偏移。

## 数据库结构

模型变更同步更新 `app/sql/001_init_schema.sql`，并为已有环境提供独立增量 SQL。增量脚本必须可审核，尽可能可重复判断；未经授权不得连接真实数据库执行。

## 外部系统

- Jenkins：保留 Job、构建号、URL、结果和轮询时间；触发成功不等于构建成功。
- Kubernetes：滚动发布完成必须基于 Deployment 条件、期望副本和 Pod 就绪情况，并有超时；查询与写操作分离。
- RabbitMQ：投递成功只代表 broker 确认；不记录消息正文，不自动重试失败项。
- 华为云：同步数据保留采集时间；手工刷新与定时同步使用同一业务服务，避免不同口径。

## 验证

最少执行：

```powershell
python -m compileall -q ops-backend/app
```

涉及纯函数或状态汇总时补最小本地测试。不得用生产 Jenkins、Kubernetes、RabbitMQ、华为云或数据库作为普通验证环境。
