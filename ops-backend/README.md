# 后端服务

FastAPI 服务入口为 `app.main:app`，所有业务接口使用 `/api/v1` 前缀。用户、角色、任务、发布记录、操作日志及华为云资源数据均使用同一个 `DB_*` 指向的数据库。

新环境建议手工执行 [app/sql/001_init_schema.sql](app/sql/001_init_schema.sql) 创建全部表结构；后端启动也会仅创建缺失表，不会修改或删除已有表字段、索引和数据。已有数据库的后续结构变更使用经审核的独立 SQL 手工执行。该脚本不包含初始管理员密码；配置 `INITIAL_ADMIN_USERNAME`、`INITIAL_ADMIN_PASSWORD` 和 `INITIAL_ADMIN_NAME` 后首次启动后端，会自动初始化系统管理员及两种内置角色。

已有数据库升级批次展示编号时，请在部署后端前执行 [app/sql/003_release_batch_display_number.sql](app/sql/003_release_batch_display_number.sql)。

新增系统配置模块时，请执行 [app/sql/004_system_config.sql](app/sql/004_system_config.sql)。

启用定时任务失败通知前，请执行 [app/sql/005_task_failure_notification.sql](app/sql/005_task_failure_notification.sql)，并在系统配置中填写 SMTP 或钉钉机器人。

复制 `.env.dev.example` 为 `.env.dev` 后运行：

```bash
pip install -r requirements.txt
python3 manage.py
```

资源数据写入 `cloud_server`、`cloud_server_metric`、`idle_server_discovery` 三张规范表。配置 `HUAWEI_ECS_*` 后，系统会每天 `01:00`（Asia/Shanghai）分页同步 `cn-south-1` 的 ECS 清单；`HUAWEI_ECS_PROJECT_IDS` 支持填写一个或多个广州项目 ID（逗号分隔）。同步按 `(provider, instance_id)` 更新，不会 `TRUNCATE`。仅当完整同步成功后，未发现的实例会标记失效，云服务器清单默认隐藏失效资源。

预发环境发布通过 `JENKINS_PRE_URL`、`JENKINS_PRE_USERNAME` 与 `JENKINS_PRE_API_TOKEN` 配置。页面提交一行一个 Job 的列表后，后端逐个调用 Jenkins 并将批次、服务明细及执行日志写入 `release_batch`、`release_item`、`release_log`。前端默认间隔由 `JENKINS_PRE_FRONTEND_INTERVAL_SECONDS`（默认 60 秒）控制，后端默认间隔由 `JENKINS_PRE_BACKEND_INTERVAL_SECONDS`（默认 20 秒）控制。旧的 `JENKINS_PRE_PASSWORD` 仍兼容读取，但建议改用 API Token。

闲置主机发现使用 CES 查询有效运行中 ECS 最近 30 个完整日的 CPU 与内存日均值，每台主机仅覆盖更新一条当前聚合结果，不保存指标快照。指标表仅保存 CPU/内存平均值、有效样本数、数据完整状态和最后同步时间。调度器每天 `02:00` 检查，距上次成功采集满 `HUAWEI_IDLE_SYNC_INTERVAL_DAYS`（默认 3）天后执行；管理员也可在页面手动同步。默认按内存平均利用率不高于 `HUAWEI_IDLE_THRESHOLD_PERCENT`（默认 30）筛选，可切换 CPU。确认闲置后，该主机在 CPU 和内存入口均隐藏 30 天。

任务计划支持内联 `Shell` 与 `Python` 脚本。脚本会以 UTF-8 临时文件执行，执行命令必须包含 `${script_path}`：Shell 默认 `bash ${script_path}`，Python 默认 `python ${script_path}`。每次执行日志会保存脚本内容的 SHA-256 摘要。
