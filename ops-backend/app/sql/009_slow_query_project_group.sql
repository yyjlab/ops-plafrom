-- 已有环境升级脚本：为当前慢 SQL 治理状态和治理历史增加项目组。
-- 执行前请先选择目标数据库，并确认两张表均尚无 project_group 列及对应索引。
-- 历史记录保持空值；不能依据负责人姓名猜测回填项目组。

ALTER TABLE `slow_query_fingerprint`
  ADD COLUMN `project_group` VARCHAR(100) NOT NULL DEFAULT ''
    COMMENT '治理项目组' AFTER `owner`,
  ADD KEY `idx_slow_query_fingerprint_project_group` (`project_group`);

ALTER TABLE `slow_query_governance_history`
  ADD COLUMN `project_group` VARCHAR(100) NOT NULL DEFAULT ''
    COMMENT '本次治理项目组' AFTER `owner`,
  ADD KEY `idx_slow_query_governance_project_group` (`project_group`);
