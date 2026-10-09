-- 运维平台 MySQL 8 初始化脚本
-- 执行前请先选择目标数据库，例如：USE ops;
-- 本文件仅用于新环境建表，不包含 ALTER TABLE，也不写入初始管理员密码。
-- 首个系统管理员由后端启动时读取 INITIAL_ADMIN_* 环境变量创建。

SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS `role` (
  `id` INT NOT NULL AUTO_INCREMENT COMMENT '角色主键',
  `name` VARCHAR(50) NOT NULL COMMENT '角色编码，例如 system_admin、normal_user',
  `description` VARCHAR(255) NOT NULL DEFAULT '' COMMENT '角色说明',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_role_name` (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='角色表';

CREATE TABLE IF NOT EXISTS `user` (
  `id` INT NOT NULL AUTO_INCREMENT COMMENT '用户主键',
  `username` VARCHAR(50) NOT NULL COMMENT '登录用户名',
  `password` VARCHAR(255) NOT NULL COMMENT '密码哈希值，不保存明文密码',
  `real_name` VARCHAR(100) NOT NULL DEFAULT '' COMMENT '用户姓名或显示名称',
  `dingtalk_union_id` VARCHAR(128) DEFAULT NULL COMMENT '钉钉用户唯一标识，仅用于扫码登录',
  `is_disabled` TINYINT NOT NULL DEFAULT 1 COMMENT '是否启用：1启用 0禁用',
  `last_login_time` DATETIME DEFAULT NULL COMMENT '最近一次登录时间',
  `last_login_ip` VARCHAR(50) NOT NULL DEFAULT '' COMMENT '最近一次登录客户端 IP',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_user_username` (`username`),
  UNIQUE KEY `uk_user_dingtalk_union_id` (`dingtalk_union_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='用户表';

CREATE TABLE IF NOT EXISTS `user_role` (
  `user_id` INT NOT NULL COMMENT '用户主键，关联 user.id',
  `role_id` INT NOT NULL COMMENT '角色主键，关联 role.id',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`user_id`, `role_id`),
  CONSTRAINT `fk_user_role_user` FOREIGN KEY (`user_id`) REFERENCES `user` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_user_role_role` FOREIGN KEY (`role_id`) REFERENCES `role` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='用户角色关联表';

CREATE TABLE IF NOT EXISTS `system_config` (
  `id` INT NOT NULL AUTO_INCREMENT COMMENT '配置主键',
  `config_key` VARCHAR(100) NOT NULL COMMENT '配置键',
  `config_value` TEXT NOT NULL COMMENT '配置值，敏感项加密保存',
  `is_secret` TINYINT NOT NULL DEFAULT 0 COMMENT '是否敏感配置：1是 0否',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_system_config_key` (`config_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='系统运行配置';

CREATE TABLE IF NOT EXISTS `application` (
  `id` INT NOT NULL AUTO_INCREMENT COMMENT '应用服务主键',
  `name` VARCHAR(100) NOT NULL COMMENT '服务名称',
  `description` VARCHAR(500) NOT NULL DEFAULT '' COMMENT '备注',
  `project_name` VARCHAR(100) NOT NULL DEFAULT '' COMMENT '项目名称',
  `project_owner` VARCHAR(100) NOT NULL DEFAULT '' COMMENT '项目负责人',
  `project_group` VARCHAR(100) NOT NULL DEFAULT '' COMMENT '项目组',
  `database_names` VARCHAR(1000) NOT NULL DEFAULT '' COMMENT '关联数据库，逗号分隔',
  `repository_url` VARCHAR(500) NOT NULL DEFAULT '' COMMENT '代码地址',
  `jenkins_url` VARCHAR(500) NOT NULL DEFAULT '' COMMENT 'Jenkins 地址',
  `is_deleted` TINYINT NOT NULL DEFAULT 0 COMMENT '是否删除：0否 1是',
  `delete_user` BIGINT DEFAULT NULL COMMENT '删除人',
  `delete_time` DATETIME DEFAULT NULL COMMENT '删除时间',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_application_deleted_name` (`is_deleted`, `name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='应用服务台账';

CREATE TABLE IF NOT EXISTS `release_service_template` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '主键',
  `release_type` VARCHAR(20) NOT NULL COMMENT '发布类型：frontend前端、backend后端',
  `service_name` VARCHAR(200) NOT NULL COMMENT '服务名称或 Jenkins Job 名称',
  `sort_order` INT NOT NULL DEFAULT 0 COMMENT '模板内发布顺序',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_release_service_template_type_name` (`release_type`, `service_name`),
  KEY `idx_release_service_template_type` (`release_type`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='发布服务模板';

CREATE TABLE IF NOT EXISTS `release_batch` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '发布批次主键',
  `batch_no` VARCHAR(20) DEFAULT NULL COMMENT '展示批次号，格式 yyyyMMddHH-序号',
  `environment` VARCHAR(20) NOT NULL DEFAULT 'pre' COMMENT '发布环境：pre预发、prod生产',
  `release_type` VARCHAR(20) NOT NULL COMMENT '发布类型：frontend前端、backend后端',
  `branch` VARCHAR(200) NOT NULL DEFAULT 'origin/master' COMMENT '发布分支或版本标识',
  `interval_seconds` INT NOT NULL DEFAULT 20 COMMENT '同批服务之间的执行间隔，单位秒',
  `source_content` TEXT NOT NULL COMMENT '提交时输入的原始服务列表内容',
  `status` VARCHAR(20) NOT NULL DEFAULT 'queued' COMMENT '批次状态：queued等待、running执行中、success成功、partial部分成功、failed失败',
  `total_count` INT NOT NULL DEFAULT 0 COMMENT '批次服务总数',
  `success_count` INT NOT NULL DEFAULT 0 COMMENT '成功服务数量',
  `failure_count` INT NOT NULL DEFAULT 0 COMMENT '失败服务数量',
  `triggered_by` BIGINT DEFAULT NULL COMMENT '发布人用户主键',
  `triggered_name` VARCHAR(50) NOT NULL DEFAULT '' COMMENT '发布人用户名快照',
  `started_at` DATETIME DEFAULT NULL COMMENT '批次开始执行时间',
  `finished_at` DATETIME DEFAULT NULL COMMENT '批次结束执行时间',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_release_batch_batch_no` (`batch_no`),
  KEY `idx_release_batch_environment_status` (`environment`, `status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='应用发布批次';

CREATE TABLE IF NOT EXISTS `release_item` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '发布明细主键',
  `release_batch_id` BIGINT NOT NULL COMMENT '所属发布批次主键，关联 release_batch.id',
  `job_name` VARCHAR(200) NOT NULL COMMENT 'Jenkins Job 名称或 Kubernetes Deployment 名称',
  `sequence` INT NOT NULL COMMENT '服务在当前批次中的执行顺序，从 1 开始',
  `status` VARCHAR(20) NOT NULL DEFAULT 'queued' COMMENT '明细状态：queued等待、triggering处理中、triggered已触发、success完成、failed失败',
  `http_status` INT DEFAULT NULL COMMENT '调用 Jenkins 接口返回的 HTTP 状态码',
  `jenkins_queue_url` VARCHAR(1000) NOT NULL DEFAULT '' COMMENT 'Jenkins 队列任务链接',
  `jenkins_queue_id` INT DEFAULT NULL COMMENT 'Jenkins 队列任务 ID',
  `jenkins_build_number` INT DEFAULT NULL COMMENT 'Jenkins 构建编号',
  `jenkins_build_url` VARCHAR(1000) NOT NULL DEFAULT '' COMMENT 'Jenkins 构建链接',
  `jenkins_result` VARCHAR(30) NOT NULL DEFAULT '' COMMENT 'Jenkins 构建结果，例如 SUCCESS、FAILURE、ABORTED',
  `jenkins_building` TINYINT NOT NULL DEFAULT 0 COMMENT 'Jenkins 是否仍在构建：1是 0否',
  `response_message` TEXT NOT NULL COMMENT '发布执行结果或错误信息',
  `triggered_at` DATETIME DEFAULT NULL COMMENT '开始触发发布时间',
  `finished_at` DATETIME DEFAULT NULL COMMENT '本服务处理完成时间',
  `deploy_mode` VARCHAR(20) NOT NULL DEFAULT 'jenkins' COMMENT '发布方式：jenkins 或 k8s',
  `namespace` VARCHAR(100) NOT NULL DEFAULT '' COMMENT 'Kubernetes 命名空间',
  `container_name` VARCHAR(200) NOT NULL DEFAULT '' COMMENT '容器名称',
  `previous_image` VARCHAR(1000) NOT NULL DEFAULT '' COMMENT '发布前镜像',
  `target_image` VARCHAR(1000) NOT NULL DEFAULT '' COMMENT '目标镜像',
  `rollout_status` VARCHAR(30) NOT NULL DEFAULT '' COMMENT 'Kubernetes 滚动发布状态，例如 rolling、success、failed',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_release_item_batch` (`release_batch_id`),
  KEY `idx_release_item_status` (`status`),
  KEY `idx_release_item_jenkins_queue_id` (`jenkins_queue_id`),
  KEY `idx_release_item_jenkins_build_number` (`jenkins_build_number`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='应用发布明细';

CREATE TABLE IF NOT EXISTS `release_log` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '发布日志主键',
  `release_batch_id` BIGINT NOT NULL COMMENT '所属发布批次主键，关联 release_batch.id',
  `release_item_id` BIGINT DEFAULT NULL COMMENT '关联发布明细主键，批次级日志为空',
  `level` VARCHAR(20) NOT NULL DEFAULT 'INFO' COMMENT '日志级别，例如 INFO、ERROR',
  `message` TEXT NOT NULL COMMENT '执行日志内容',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_release_log_batch` (`release_batch_id`),
  KEY `idx_release_log_item` (`release_item_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='应用发布执行日志';

CREATE TABLE IF NOT EXISTS `scheduled_task` (
  `id` INT NOT NULL AUTO_INCREMENT COMMENT '任务主键',
  `name` VARCHAR(100) NOT NULL COMMENT '任务名称',
  `type` VARCHAR(20) NOT NULL COMMENT '脚本类型：shell 或 python',
  `cron` VARCHAR(100) NOT NULL DEFAULT '' COMMENT 'Cron 表达式，留空表示仅手动执行',
  `command` VARCHAR(255) NOT NULL DEFAULT '' COMMENT '执行命令模板，必须包含 ${script_path}',
  `content` MEDIUMTEXT COMMENT '在线编辑的脚本正文，按 UTF-8 临时文件执行',
  `description` VARCHAR(500) NOT NULL DEFAULT '' COMMENT '任务说明',
  `enabled` TINYINT NOT NULL DEFAULT 1 COMMENT '是否启用：1是 0否',
  `notify_on_failure` TINYINT NOT NULL DEFAULT 0 COMMENT '失败或超时时是否通知：1是 0否',
  `notify_emails` VARCHAR(1000) NOT NULL DEFAULT '' COMMENT '失败通知收件邮箱，逗号分隔',
  `status` VARCHAR(20) NOT NULL DEFAULT 'idle' COMMENT '最近执行状态：idle、running、success、failed、timeout',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_scheduled_task_enabled` (`enabled`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='任务计划表';

CREATE TABLE IF NOT EXISTS `scheduled_task_log` (
  `id` INT NOT NULL AUTO_INCREMENT COMMENT '任务执行日志主键',
  `task_id` INT NOT NULL COMMENT '所属任务主键，关联 scheduled_task.id',
  `status` VARCHAR(20) NOT NULL COMMENT '执行结果：success、failed、timeout',
  `start_time` DATETIME DEFAULT NULL COMMENT '任务开始执行时间',
  `end_time` DATETIME DEFAULT NULL COMMENT '任务结束执行时间',
  `duration` DOUBLE NOT NULL DEFAULT 0 COMMENT '执行耗时，单位秒',
  `output` TEXT COMMENT '标准输出内容',
  `error_msg` TEXT COMMENT '错误输出或异常信息',
  `trigger_type` VARCHAR(20) NOT NULL DEFAULT 'scheduled' COMMENT '触发方式：scheduled定时、manual手动',
  `triggered_by` INT DEFAULT NULL COMMENT '手动触发人用户主键；定时任务为空',
  `script_sha256` VARCHAR(64) NOT NULL DEFAULT '' COMMENT '脚本内容 SHA-256',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_task_log_task` (`task_id`),
  KEY `idx_task_log_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='任务执行日志';

CREATE TABLE IF NOT EXISTS `operation_log` (
  `id` INT NOT NULL AUTO_INCREMENT COMMENT '操作日志主键',
  `user_id` INT DEFAULT NULL COMMENT '操作人用户主键，匿名请求为空',
  `username` VARCHAR(50) NOT NULL DEFAULT '' COMMENT '操作人用户名快照',
  `module` VARCHAR(50) NOT NULL COMMENT '所属功能模块',
  `action` VARCHAR(100) NOT NULL COMMENT '操作名称或接口动作',
  `method` VARCHAR(10) NOT NULL COMMENT 'HTTP 请求方法',
  `path` VARCHAR(255) NOT NULL COMMENT '请求接口路径',
  `client_ip` VARCHAR(64) NOT NULL DEFAULT '' COMMENT '客户端 IP 地址',
  `status_code` INT NOT NULL COMMENT 'HTTP 响应状态码',
  `detail` TEXT COMMENT '附加操作详情',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_operation_log_user` (`user_id`),
  KEY `idx_operation_log_module` (`module`),
  KEY `idx_operation_log_time` (`create_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='不可修改的操作审计日志';

CREATE TABLE IF NOT EXISTS `cloud_server` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '云服务器主键',
  `provider` VARCHAR(30) NOT NULL DEFAULT 'huawei' COMMENT '云厂商',
  `instance_id` VARCHAR(100) NOT NULL COMMENT '云主机实例 ID',
  `name` VARCHAR(150) NOT NULL DEFAULT '' COMMENT '云主机名称',
  `region` VARCHAR(80) NOT NULL DEFAULT '' COMMENT '云服务区域',
  `project_id` VARCHAR(100) NOT NULL DEFAULT '' COMMENT '云厂商项目 ID',
  `status` VARCHAR(30) NOT NULL DEFAULT '' COMMENT '云主机运行状态',
  `flavor` VARCHAR(120) NOT NULL DEFAULT '' COMMENT '实例规格名称',
  `private_ip` VARCHAR(100) NOT NULL DEFAULT '' COMMENT '私网 IP，多个地址以逗号分隔',
  `public_ip` VARCHAR(100) NOT NULL DEFAULT '' COMMENT '公网 IP，多个地址以逗号分隔',
  `vcpu` INT NOT NULL DEFAULT 0 COMMENT 'vCPU 核数',
  `memory_gb` DOUBLE NOT NULL DEFAULT 0 COMMENT '内存容量，单位 GB',
  `os_type` VARCHAR(120) NOT NULL DEFAULT '' COMMENT '操作系统名称或类型',
  `source_data` TEXT COMMENT '云厂商接口原始响应 JSON',
  `last_sync_time` DATETIME DEFAULT NULL COMMENT '本记录最后同步更新时间',
  `last_seen_at` DATETIME DEFAULT NULL COMMENT '最近一次完整同步发现时间',
  `sync_batch_id` VARCHAR(36) NOT NULL DEFAULT '' COMMENT '最近同步批次',
  `is_active` TINYINT NOT NULL DEFAULT 1 COMMENT '是否在当前同步范围：1是 0否',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_cloud_server_provider_instance` (`provider`, `instance_id`),
  KEY `idx_cloud_server_active` (`is_active`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='云服务器清单';

CREATE TABLE IF NOT EXISTS `cloud_server_metric` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '监控聚合记录主键',
  `server_id` BIGINT NOT NULL COMMENT '云服务器主键，关联 cloud_server.id',
  `sample_time` DATETIME NOT NULL COMMENT '本次监控数据采集完成时间',
  `cpu_usage_avg` DOUBLE NOT NULL DEFAULT 0 COMMENT '统计窗口内 CPU 平均利用率，百分比',
  `memory_usage_avg` DOUBLE NOT NULL DEFAULT 0 COMMENT '统计窗口内内存平均利用率，百分比',
  `cpu_sample_count` INT NOT NULL DEFAULT 0 COMMENT 'CPU有效样本数',
  `memory_sample_count` INT NOT NULL DEFAULT 0 COMMENT '内存有效样本数',
  `data_status` VARCHAR(20) NOT NULL DEFAULT 'incomplete' COMMENT '监控数据状态：complete完整、incomplete不完整',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_cloud_server_metric_server` (`server_id`),
  KEY `idx_cloud_metric_sample_time` (`sample_time`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='云服务器监控指标';

CREATE TABLE IF NOT EXISTS `idle_server_discovery` (
  `id` BIGINT NOT NULL AUTO_INCREMENT COMMENT '闲置主机发现记录主键',
  `server_id` BIGINT NOT NULL COMMENT '云服务器主键，关联 cloud_server.id',
  `cpu_usage_avg` DOUBLE NOT NULL DEFAULT 0 COMMENT '最近 30 天 CPU 平均利用率，百分比',
  `memory_usage_avg` DOUBLE NOT NULL DEFAULT 0 COMMENT '最近 30 天内存平均利用率，百分比',
  `status` VARCHAR(20) NOT NULL DEFAULT 'pending' COMMENT '处理状态：pending待确认、confirmed已确认闲置、resolved已恢复、incomplete数据不完整',
  `detected_time` DATETIME NOT NULL COMMENT '监控数据采集完成时间',
  `handled_user` BIGINT DEFAULT NULL COMMENT '确认或处理人用户主键',
  `handled_time` DATETIME DEFAULT NULL COMMENT '确认或处理时间',
  `confirm_expire_time` DATETIME DEFAULT NULL COMMENT '确认有效期截止时间',
  `trigger_criteria` VARCHAR(20) NOT NULL DEFAULT '' COMMENT 'cpu/memory/cpu,memory',
  `remark` VARCHAR(500) NOT NULL DEFAULT '' COMMENT '确认或处置备注',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_idle_server_discovery_server` (`server_id`),
  KEY `idx_idle_server_status` (`status`),
  KEY `idx_idle_server_server` (`server_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='闲置主机发现记录';

CREATE TABLE IF NOT EXISTS `mq_publish_batch` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `exchange_name` VARCHAR(200) NOT NULL DEFAULT 'amq.default',
  `routing_key` VARCHAR(500) NOT NULL,
  `headers_json` TEXT NOT NULL,
  `payload_mode` VARCHAR(20) NOT NULL DEFAULT 'raw',
  `message_template` TEXT NOT NULL,
  `interval_milliseconds` INT NOT NULL DEFAULT 500,
  `delivery_mode` INT NOT NULL DEFAULT 2,
  `status` VARCHAR(20) NOT NULL DEFAULT 'queued',
  `total_count` INT NOT NULL DEFAULT 0,
  `success_count` INT NOT NULL DEFAULT 0,
  `failure_count` INT NOT NULL DEFAULT 0,
  `created_by` BIGINT DEFAULT NULL,
  `created_name` VARCHAR(50) NOT NULL DEFAULT '',
  `started_at` DATETIME DEFAULT NULL,
  `finished_at` DATETIME DEFAULT NULL,
  `create_user` BIGINT DEFAULT NULL,
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP,
  `update_user` BIGINT DEFAULT NULL,
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_mq_publish_batch_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='MQ消息批量投递批次';

CREATE TABLE IF NOT EXISTS `mq_publish_item` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `batch_id` BIGINT NOT NULL,
  `sequence` INT NOT NULL,
  `payload` TEXT NOT NULL COMMENT '消息正文',
  `status` VARCHAR(20) NOT NULL DEFAULT 'queued',
  `http_status` INT DEFAULT NULL,
  `routed` TINYINT DEFAULT NULL,
  `response_message` TEXT NOT NULL,
  `finished_at` DATETIME DEFAULT NULL,
  `create_user` BIGINT DEFAULT NULL,
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP,
  `update_user` BIGINT DEFAULT NULL,
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_mq_publish_item_batch` (`batch_id`),
  KEY `idx_mq_publish_item_status` (`status`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='MQ消息批量投递明细';

CREATE TABLE IF NOT EXISTS `slow_query_fingerprint` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `fingerprint` VARCHAR(64) NOT NULL COMMENT '实例、数据库和归一化 SQL 的 SHA-256',
  `instance_id` VARCHAR(128) NOT NULL DEFAULT '' COMMENT 'RDS 实例 ID',
  `host` VARCHAR(128) NOT NULL DEFAULT '' COMMENT 'RDS 主机',
  `database_name` VARCHAR(128) NOT NULL DEFAULT '' COMMENT '数据库名',
  `db_user` VARCHAR(128) NOT NULL DEFAULT '' COMMENT '数据库用户',
  `operation_type` VARCHAR(20) NOT NULL DEFAULT '' COMMENT 'SQL 操作类型',
  `normalized_sql` TEXT NOT NULL COMMENT '已移除字面量的 SQL 模板',
  `sample_raw_sql` MEDIUMTEXT NOT NULL COMMENT '最近原始 SQL 定位样本，最长 64KB',
  `sample_occurred_at` DATETIME DEFAULT NULL COMMENT '定位样本发生时间',
  `sample_stream_name` VARCHAR(128) NOT NULL DEFAULT '' COMMENT '定位样本 LTS 日志流',
  `sample_truncated` TINYINT NOT NULL DEFAULT 0 COMMENT '定位样本是否截断',
  `governance_status` VARCHAR(20) NOT NULL DEFAULT 'pending' COMMENT 'pending/processing/resolved/ignored',
  `owner` VARCHAR(100) NOT NULL DEFAULT '' COMMENT '治理负责人',
  `project_group` VARCHAR(100) NOT NULL DEFAULT '' COMMENT '治理项目组',
  `remark` VARCHAR(500) NOT NULL DEFAULT '' COMMENT '治理备注',
  `governance_updated_at` DATETIME DEFAULT NULL COMMENT '治理状态最后更新时间',
  `first_seen_at` DATETIME NOT NULL COMMENT '首次出现时间',
  `last_seen_at` DATETIME NOT NULL COMMENT '最近出现时间',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_slow_query_fingerprint` (`fingerprint`),
  KEY `idx_slow_query_fingerprint_instance` (`instance_id`),
  KEY `idx_slow_query_fingerprint_database` (`database_name`),
  KEY `idx_slow_query_fingerprint_status` (`governance_status`),
  KEY `idx_slow_query_fingerprint_project_group` (`project_group`),
  KEY `idx_slow_query_fingerprint_last_seen` (`last_seen_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='慢 SQL 指纹';

CREATE TABLE IF NOT EXISTS `slow_query_event` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `fingerprint_id` BIGINT NOT NULL COMMENT '慢 SQL 指纹主键',
  `source_key` VARCHAR(64) NOT NULL COMMENT 'LTS 日志事件唯一键',
  `source_line_num` VARCHAR(64) NOT NULL DEFAULT '' COMMENT 'LTS 日志行号',
  `occurred_at` DATETIME NOT NULL COMMENT '北京时间发生时间',
  `query_time` DOUBLE NOT NULL DEFAULT 0 COMMENT '查询耗时秒',
  `lock_time` DOUBLE NOT NULL DEFAULT 0 COMMENT '锁等待秒',
  `rows_examined` BIGINT NOT NULL DEFAULT 0 COMMENT '扫描行数',
  `rows_sent` BIGINT NOT NULL DEFAULT 0 COMMENT '返回行数',
  `killed` TINYINT NOT NULL DEFAULT 0 COMMENT '是否被终止',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_slow_query_event_source` (`source_key`),
  KEY `idx_slow_query_event_time` (`occurred_at`),
  KEY `idx_slow_query_event_fingerprint_time` (`fingerprint_id`, `occurred_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='慢 SQL 事件';

CREATE TABLE IF NOT EXISTS `slow_query_sync_run` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `trigger_type` VARCHAR(20) NOT NULL COMMENT 'scheduled/manual/retry',
  `status` VARCHAR(20) NOT NULL DEFAULT 'running' COMMENT 'running/success/failed',
  `window_start` DATETIME NOT NULL COMMENT '北京时间同步窗口开始',
  `window_end` DATETIME NOT NULL COMMENT '北京时间同步窗口结束',
  `started_at` DATETIME NOT NULL COMMENT '开始时间',
  `finished_at` DATETIME DEFAULT NULL COMMENT '完成时间',
  `fetched_count` INT NOT NULL DEFAULT 0 COMMENT 'LTS 返回数量',
  `inserted_count` INT NOT NULL DEFAULT 0 COMMENT '新增事件数量',
  `duplicate_count` INT NOT NULL DEFAULT 0 COMMENT '重复事件数量',
  `skipped_count` INT NOT NULL DEFAULT 0 COMMENT '无法解析数量',
  `deleted_count` INT NOT NULL DEFAULT 0 COMMENT '清理过期事件数量',
  `error_message` VARCHAR(1000) NOT NULL DEFAULT '' COMMENT '脱敏失败原因',
  `created_by_name` VARCHAR(50) NOT NULL DEFAULT '' COMMENT '手动同步发起人',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_slow_query_sync_status_started` (`status`, `started_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='慢 SQL 同步记录';

CREATE TABLE IF NOT EXISTS `slow_query_export_run` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `status` VARCHAR(20) NOT NULL DEFAULT 'queued' COMMENT 'queued/running/success/failed/expired',
  `filters_json` TEXT NOT NULL COMMENT '导出筛选条件',
  `selection_json` MEDIUMTEXT NOT NULL COMMENT '创建任务时冻结的导出指纹和指标',
  `event_watermark_id` BIGINT NOT NULL DEFAULT 0 COMMENT '导出创建时的慢 SQL 事件水位',
  `total_count` INT NOT NULL DEFAULT 0 COMMENT '待导出 SQL 指纹数量',
  `exported_count` INT NOT NULL DEFAULT 0 COMMENT '已写入 CSV 数量',
  `file_name` VARCHAR(255) NOT NULL DEFAULT '' COMMENT '下载文件名',
  `file_path` VARCHAR(500) NOT NULL DEFAULT '' COMMENT '服务端临时文件路径',
  `file_size` BIGINT NOT NULL DEFAULT 0 COMMENT 'CSV 文件字节数',
  `error_message` VARCHAR(1000) NOT NULL DEFAULT '' COMMENT '导出失败原因',
  `started_at` DATETIME DEFAULT NULL COMMENT '后台任务开始时间',
  `finished_at` DATETIME DEFAULT NULL COMMENT '后台任务完成时间',
  `expires_at` DATETIME DEFAULT NULL COMMENT '文件过期时间',
  `created_by_name` VARCHAR(50) NOT NULL DEFAULT '' COMMENT '导出发起人',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_slow_query_export_status_started` (`status`, `started_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='慢 SQL CSV 导出任务';

CREATE TABLE IF NOT EXISTS `slow_query_governance_history` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `fingerprint_id` BIGINT NOT NULL COMMENT '慢 SQL 指纹主键',
  `status` VARCHAR(20) NOT NULL COMMENT '本次治理状态',
  `owner` VARCHAR(100) NOT NULL DEFAULT '' COMMENT '本次治理负责人',
  `project_group` VARCHAR(100) NOT NULL DEFAULT '' COMMENT '本次治理项目组',
  `remark` VARCHAR(500) NOT NULL DEFAULT '' COMMENT '本次治理备注',
  `changed_at` DATETIME NOT NULL COMMENT '治理操作时间',
  `changed_by_name` VARCHAR(50) NOT NULL DEFAULT '' COMMENT '治理操作人',
  `baseline_window_start` DATETIME DEFAULT NULL COMMENT '整改前对比窗口开始',
  `baseline_window_end` DATETIME DEFAULT NULL COMMENT '整改前对比窗口结束',
  `baseline_event_count` INT NOT NULL DEFAULT 0 COMMENT '整改前出现次数',
  `baseline_total_query_time` DOUBLE NOT NULL DEFAULT 0 COMMENT '整改前累计耗时秒',
  `observation_window_end` DATETIME DEFAULT NULL COMMENT '整改后观察窗口结束',
  `after_event_count` INT NOT NULL DEFAULT 0 COMMENT '整改后出现次数',
  `after_total_query_time` DOUBLE NOT NULL DEFAULT 0 COMMENT '整改后累计耗时秒',
  `effect_status` VARCHAR(20) NOT NULL DEFAULT '' COMMENT 'observing/improved/recurring',
  `evaluated_at` DATETIME DEFAULT NULL COMMENT '成效固化时间',
  `create_user` BIGINT DEFAULT NULL COMMENT '创建人',
  `create_time` DATETIME DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
  `update_user` BIGINT DEFAULT NULL COMMENT '更新人',
  `update_time` DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',
  PRIMARY KEY (`id`),
  KEY `idx_slow_query_governance_fingerprint` (`fingerprint_id`),
  KEY `idx_slow_query_governance_fingerprint_changed` (`fingerprint_id`, `changed_at`),
  KEY `idx_slow_query_governance_effect` (`effect_status`, `observation_window_end`),
  KEY `idx_slow_query_governance_project_group` (`project_group`),
  KEY `idx_slow_query_governance_changed_at` (`changed_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='慢 SQL 治理历史与成效快照';
