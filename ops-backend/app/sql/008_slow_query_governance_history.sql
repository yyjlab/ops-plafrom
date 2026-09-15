-- Existing environments: persist governance actions and finalized effect snapshots.
-- This table is intentionally not covered by the 30-day raw-event cleanup.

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
  `effect_status` VARCHAR(20) NOT NULL DEFAULT '' COMMENT 'observing/improved/recurring/reopened',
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
