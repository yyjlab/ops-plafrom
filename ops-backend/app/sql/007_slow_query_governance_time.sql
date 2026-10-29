-- 已有环境升级脚本：为慢 SQL 治理操作增加独立的变更时间。
-- 执行前请先选择目标数据库，并确认 slow_query_fingerprint 尚无 governance_updated_at 列。
-- 历史记录保持 NULL；通用 update_time 可能已被 LTS 同步更新，不能作为治理时间回填。

ALTER TABLE `slow_query_fingerprint`
  ADD COLUMN `governance_updated_at` DATETIME DEFAULT NULL
    COMMENT '治理状态最后更新时间' AFTER `remark`;
