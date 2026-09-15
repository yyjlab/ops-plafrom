# 后端服务

FastAPI 服务入口为 `app.main:app`，所有业务接口使用 `/api/v1` 前缀。用户、角色、任务、发布记录、操作日志及华为云资源数据均使用同一个 `DB_*` 指向的数据库。

新环境建议手工执行 [app/sql/001_init_schema.sql](app/sql/001_init_schema.sql) 创建全部表结构；后端启动也会仅创建缺失表，不会修改或删除已有表字段、索引和数据。已有数据库的后续结构变更使用经审核的独立 SQL 手工执行。该脚本不包含初始管理员密码；配置 `INITIAL_ADMIN_USERNAME`、`INITIAL_ADMIN_PASSWORD` 和 `INITIAL_ADMIN_NAME` 后首次启动后端，会自动初始化系统管理员及两种内置角色。

已有数据库升级批次展示编号时，请在部署后端前执行 [app/sql/003_release_batch_display_number.sql](app/sql/003_release_batch_display_number.sql)。

新增系统配置模块时，请执行 [app/sql/004_system_config.sql](app/sql/004_system_config.sql)。

启用定时任务失败通知前，请执行 [app/sql/005_task_failure_notification.sql](app/sql/005_task_failure_notification.sql)，并在系统配置中填写 SMTP 或钉钉机器人。

已有数据库启用慢 SQL 治理前，请执行 [app/sql/006_slow_query.sql](app/sql/006_slow_query.sql)。已部署过慢 SQL 模块的环境还需依次执行 [app/sql/007_slow_query_governance_time.sql](app/sql/007_slow_query_governance_time.sql)、[app/sql/008_slow_query_governance_history.sql](app/sql/008_slow_query_governance_history.sql)、[app/sql/009_slow_query_project_group.sql](app/sql/009_slow_query_project_group.sql)。定位样本列由 [app/sql/010_slow_query_location_sample.sql](app/sql/010_slow_query_location_sample.sql) 增加，执行前应先按文件注释确认缺列。

复制 `.env.dev.example` 为 `.env.dev` 后运行：

```bash
pip install -r requirements.txt
python3 manage.py
```

资源数据写入 `cloud_server`、`cloud_server_metric`、`idle_server_discovery` 三张规范表。配置 `HUAWEI_ECS_*` 后，系统会每天 `01:00`（Asia/Shanghai）分页同步 `cn-south-1` 的 ECS 清单；`HUAWEI_ECS_PROJECT_IDS` 支持填写一个或多个广州项目 ID（逗号分隔）。同步按 `(provider, instance_id)` 更新，不会 `TRUNCATE`。仅当完整同步成功后，未发现的实例会标记失效，云服务器清单默认隐藏失效资源。

预发环境发布通过 `JENKINS_PRE_URL`、`JENKINS_PRE_USERNAME` 与 `JENKINS_PRE_API_TOKEN` 配置。页面提交一行一个 Job 的列表后，后端逐个调用 Jenkins 并将批次、服务明细及执行日志写入 `release_batch`、`release_item`、`release_log`。前端默认间隔由 `JENKINS_PRE_FRONTEND_INTERVAL_SECONDS`（默认 60 秒）控制，后端默认间隔由 `JENKINS_PRE_BACKEND_INTERVAL_SECONDS`（默认 20 秒）控制。旧的 `JENKINS_PRE_PASSWORD` 仍兼容读取，但建议改用 API Token。

闲置主机发现使用 CES 查询有效运行中 ECS 最近 30 个完整日的 CPU 与内存日均值，每台主机仅覆盖更新一条当前聚合结果，不保存指标快照。指标表仅保存 CPU/内存平均值、有效样本数、数据完整状态和最后采集时间。调度器每天 `02:00` 固定采集；管理员也可在页面手工额外同步，手工同步不会影响次日定时采集。默认按内存平均利用率不高于 `HUAWEI_IDLE_THRESHOLD_PERCENT`（默认 30）筛选，可切换 CPU。确认闲置后，该主机在 CPU 和内存入口均隐藏 30 天。

慢 SQL 治理复用 `HUAWEI_ECS_AK/SK` 只读查询 LTS 日志组 `recovery-cce-pro-log`、日志流 `long-query-pro,long-query-mall-pro`。设置 `HUAWEI_LTS_SLOW_QUERY_ENABLED=true` 后，每天 `04:00` 拉取前一个北京时间自然日；管理员可手动补拉最近 3 小时、昨天完整日志或最近 7 天内最长 24 小时的自定义窗口。`normal_user` 与 `system_admin` 均可查询、复制定位样本并维护治理记录，手动同步仍仅限 `system_admin`。平台保存已移除字面量的 SQL 模板、性能指标，以及每个指纹一条最近的原始 SQL 定位样本；样本按 UTF-8 最多 64 KB，原始事件、样本和同步记录最多保留 30 天。治理操作、被治理的 SQL 指纹和已固化成效长期保留。入库由 `SLOW_QUERY_DB_BATCH_SIZE` 控制，默认每 500 条提交一次。

任务计划支持内联 `Shell` 与 `Python` 脚本。脚本会以 UTF-8 临时文件执行，执行命令必须包含 `${script_path}`：Shell 默认 `bash ${script_path}`，Python 默认 `python ${script_path}`。每次执行日志会保存脚本内容的 SHA-256 摘要。
