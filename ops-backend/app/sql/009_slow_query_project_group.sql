-- Existing environments: add a durable project-group dimension to current
-- governance state and governance history. Historical rows intentionally stay
-- empty because owner names are not a reliable source for project-group backfill.

SET @column_exists = (
  SELECT COUNT(*) FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = 'slow_query_fingerprint'
    AND COLUMN_NAME = 'project_group'
);
SET @ddl = IF(
  @column_exists = 0,
  'ALTER TABLE `slow_query_fingerprint` ADD COLUMN `project_group` VARCHAR(100) NOT NULL DEFAULT '''' COMMENT ''治理项目组'' AFTER `owner`',
  'SELECT 1'
);
PREPARE statement FROM @ddl;
EXECUTE statement;
DEALLOCATE PREPARE statement;

SET @index_exists = (
  SELECT COUNT(*) FROM information_schema.STATISTICS
  WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = 'slow_query_fingerprint'
    AND COLUMN_NAME = 'project_group'
);
SET @ddl = IF(
  @index_exists = 0,
  'ALTER TABLE `slow_query_fingerprint` ADD INDEX `idx_slow_query_fingerprint_project_group` (`project_group`)',
  'SELECT 1'
);
PREPARE statement FROM @ddl;
EXECUTE statement;
DEALLOCATE PREPARE statement;

SET @column_exists = (
  SELECT COUNT(*) FROM information_schema.COLUMNS
  WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = 'slow_query_governance_history'
    AND COLUMN_NAME = 'project_group'
);
SET @ddl = IF(
  @column_exists = 0,
  'ALTER TABLE `slow_query_governance_history` ADD COLUMN `project_group` VARCHAR(100) NOT NULL DEFAULT '''' COMMENT ''本次治理项目组'' AFTER `owner`',
  'SELECT 1'
);
PREPARE statement FROM @ddl;
EXECUTE statement;
DEALLOCATE PREPARE statement;

SET @index_exists = (
  SELECT COUNT(*) FROM information_schema.STATISTICS
  WHERE TABLE_SCHEMA = DATABASE()
    AND TABLE_NAME = 'slow_query_governance_history'
    AND COLUMN_NAME = 'project_group'
);
SET @ddl = IF(
  @index_exists = 0,
  'ALTER TABLE `slow_query_governance_history` ADD INDEX `idx_slow_query_governance_project_group` (`project_group`)',
  'SELECT 1'
);
PREPARE statement FROM @ddl;
EXECUTE statement;
DEALLOCATE PREPARE statement;
