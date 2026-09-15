-- Existing environments: retain a timestamp dedicated to governance changes.
-- It intentionally remains NULL for historical rows because generic update_time
-- may have been changed by LTS synchronization and is not a reliable backfill.

SET @column_exists = (
  SELECT COUNT(*)
  FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = 'slow_query_fingerprint'
    AND COLUMN_NAME = 'governance_updated_at'
);
SET @ddl = IF(
  @column_exists = 0,
  'ALTER TABLE `slow_query_fingerprint` ADD COLUMN `governance_updated_at` DATETIME DEFAULT NULL COMMENT ''治理状态最后更新时间'' AFTER `remark`',
  'SELECT 1'
);
PREPARE statement FROM @ddl;
EXECUTE statement;
DEALLOCATE PREPARE statement;
