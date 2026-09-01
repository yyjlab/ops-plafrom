-- 已有环境升级脚本：补充 Jenkins 构建追踪字段。
-- 执行前请先选择目标数据库，例如：USE ops;

ALTER TABLE `release_item`
  ADD COLUMN `jenkins_queue_id` INT DEFAULT NULL COMMENT 'Jenkins 队列任务 ID' AFTER `jenkins_queue_url`,
  ADD COLUMN `jenkins_build_number` INT DEFAULT NULL COMMENT 'Jenkins 构建编号' AFTER `jenkins_queue_id`,
  ADD COLUMN `jenkins_build_url` VARCHAR(1000) NOT NULL DEFAULT '' COMMENT 'Jenkins 构建链接' AFTER `jenkins_build_number`,
  ADD COLUMN `jenkins_result` VARCHAR(30) NOT NULL DEFAULT '' COMMENT 'Jenkins 构建结果，例如 SUCCESS、FAILURE、ABORTED' AFTER `jenkins_build_url`,
  ADD COLUMN `jenkins_building` TINYINT NOT NULL DEFAULT 0 COMMENT 'Jenkins 是否仍在构建：1是 0否' AFTER `jenkins_result`,
  ADD KEY `idx_release_item_jenkins_queue_id` (`jenkins_queue_id`),
  ADD KEY `idx_release_item_jenkins_build_number` (`jenkins_build_number`);
