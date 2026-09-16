from sqlalchemy import BigInteger, Column, DateTime, Float, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.mysql import DOUBLE, MEDIUMTEXT, TINYINT

from app.db.session import Base
from app.models.base import AuditColumns


class SlowQueryFingerprint(AuditColumns, Base):
    __tablename__ = "slow_query_fingerprint"
    __table_args__ = (UniqueConstraint("fingerprint", name="uk_slow_query_fingerprint"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    fingerprint = Column(String(64), nullable=False, comment="实例、数据库和归一化 SQL 的 SHA-256")
    instance_id = Column(String(128), nullable=False, default="", index=True, comment="RDS 实例 ID")
    host = Column(String(128), nullable=False, default="", comment="RDS 主机")
    database_name = Column(String(128), nullable=False, default="", index=True, comment="数据库名")
    db_user = Column(String(128), nullable=False, default="", comment="数据库用户")
    operation_type = Column(String(20), nullable=False, default="", comment="SQL 操作类型")
    normalized_sql = Column(Text, nullable=False, comment="已移除字面量的 SQL 模板")
    sample_raw_sql = Column(
        Text().with_variant(MEDIUMTEXT(), "mysql"),
        nullable=False,
        default="",
        comment="最近原始 SQL 定位样本，最长 64KB",
    )
    sample_occurred_at = Column(DateTime, nullable=True, comment="定位样本发生时间")
    sample_stream_name = Column(String(128), nullable=False, default="", comment="定位样本 LTS 日志流")
    sample_truncated = Column(
        Integer().with_variant(TINYINT(), "mysql"),
        nullable=False,
        default=0,
        comment="定位样本是否截断",
    )
    governance_status = Column(String(20), nullable=False, default="pending", index=True, comment="pending/processing/resolved/ignored")
    owner = Column(String(100), nullable=False, default="", comment="治理负责人")
    project_group = Column(String(100), nullable=False, default="", index=True, comment="治理项目组")
    remark = Column(String(500), nullable=False, default="", comment="治理备注")
    governance_updated_at = Column(DateTime, nullable=True, comment="治理状态最后更新时间")
    first_seen_at = Column(DateTime, nullable=False, comment="首次出现时间")
    last_seen_at = Column(DateTime, nullable=False, index=True, comment="最近出现时间")


class SlowQueryEvent(AuditColumns, Base):
    __tablename__ = "slow_query_event"
    __table_args__ = (
        UniqueConstraint("source_key", name="uk_slow_query_event_source"),
        Index("idx_slow_query_event_fingerprint_time", "fingerprint_id", "occurred_at"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    fingerprint_id = Column(BigInteger, nullable=False, comment="慢 SQL 指纹主键")
    source_key = Column(String(64), nullable=False, comment="LTS 日志事件唯一键")
    source_line_num = Column(String(64), nullable=False, default="", comment="LTS 日志行号")
    occurred_at = Column(DateTime, nullable=False, index=True, comment="北京时间发生时间")
    query_time = Column(Float().with_variant(DOUBLE(), "mysql"), nullable=False, default=0, comment="查询耗时秒")
    lock_time = Column(Float().with_variant(DOUBLE(), "mysql"), nullable=False, default=0, comment="锁等待秒")
    rows_examined = Column(BigInteger, nullable=False, default=0, comment="扫描行数")
    rows_sent = Column(BigInteger, nullable=False, default=0, comment="返回行数")
    killed = Column(Integer().with_variant(TINYINT(), "mysql"), nullable=False, default=0, comment="是否被终止")


class SlowQueryGovernanceHistory(AuditColumns, Base):
    __tablename__ = "slow_query_governance_history"
    __table_args__ = (
        Index("idx_slow_query_governance_fingerprint_changed", "fingerprint_id", "changed_at"),
        Index("idx_slow_query_governance_effect", "effect_status", "observation_window_end"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    fingerprint_id = Column(BigInteger, nullable=False, index=True, comment="慢 SQL 指纹主键")
    status = Column(String(20), nullable=False, comment="本次治理状态")
    owner = Column(String(100), nullable=False, default="", comment="本次治理负责人")
    project_group = Column(String(100), nullable=False, default="", index=True, comment="本次治理项目组")
    remark = Column(String(500), nullable=False, default="", comment="本次治理备注")
    changed_at = Column(DateTime, nullable=False, index=True, comment="治理操作时间")
    changed_by_name = Column(String(50), nullable=False, default="", comment="治理操作人")
    baseline_window_start = Column(DateTime, nullable=True, comment="整改前对比窗口开始")
    baseline_window_end = Column(DateTime, nullable=True, comment="整改前对比窗口结束")
    baseline_event_count = Column(Integer, nullable=False, default=0, comment="整改前出现次数")
    baseline_total_query_time = Column(Float().with_variant(DOUBLE(), "mysql"), nullable=False, default=0, comment="整改前累计耗时秒")
    observation_window_end = Column(DateTime, nullable=True, comment="整改后观察窗口结束")
    after_event_count = Column(Integer, nullable=False, default=0, comment="整改后出现次数")
    after_total_query_time = Column(Float().with_variant(DOUBLE(), "mysql"), nullable=False, default=0, comment="整改后累计耗时秒")
    effect_status = Column(String(20), nullable=False, default="", index=True, comment="observing/improved/recurring/reopened")
    evaluated_at = Column(DateTime, nullable=True, comment="成效固化时间")


class SlowQuerySyncRun(AuditColumns, Base):
    __tablename__ = "slow_query_sync_run"
    __table_args__ = (Index("idx_slow_query_sync_status_started", "status", "started_at"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    trigger_type = Column(String(20), nullable=False, comment="scheduled/manual/retry")
    status = Column(String(20), nullable=False, default="running", comment="running/success/failed")
    window_start = Column(DateTime, nullable=False, comment="北京时间同步窗口开始")
    window_end = Column(DateTime, nullable=False, comment="北京时间同步窗口结束")
    started_at = Column(DateTime, nullable=False, comment="开始时间")
    finished_at = Column(DateTime, nullable=True, comment="完成时间")
    fetched_count = Column(Integer, nullable=False, default=0, comment="LTS 返回数量")
    inserted_count = Column(Integer, nullable=False, default=0, comment="新增事件数量")
    duplicate_count = Column(Integer, nullable=False, default=0, comment="重复事件数量")
    skipped_count = Column(Integer, nullable=False, default=0, comment="无法解析数量")
    deleted_count = Column(Integer, nullable=False, default=0, comment="清理过期事件数量")
    error_message = Column(String(1000), nullable=False, default="", comment="脱敏失败原因")
    created_by_name = Column(String(50), nullable=False, default="", comment="手动同步发起人")


class SlowQueryExportRun(AuditColumns, Base):
    __tablename__ = "slow_query_export_run"
    __table_args__ = (Index("idx_slow_query_export_status_started", "status", "started_at"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    status = Column(String(20), nullable=False, default="queued", comment="queued/running/success/failed/expired")
    filters_json = Column(Text, nullable=False, default="{}", comment="导出筛选条件")
    selection_json = Column(
        Text().with_variant(MEDIUMTEXT(), "mysql"),
        nullable=False,
        default="[]",
        comment="创建任务时冻结的导出指纹和指标",
    )
    event_watermark_id = Column(BigInteger, nullable=False, default=0, comment="导出创建时的慢 SQL 事件水位")
    total_count = Column(Integer, nullable=False, default=0, comment="待导出 SQL 指纹数量")
    exported_count = Column(Integer, nullable=False, default=0, comment="已写入 CSV 数量")
    file_name = Column(String(255), nullable=False, default="", comment="下载文件名")
    file_path = Column(String(500), nullable=False, default="", comment="服务端临时文件路径")
    file_size = Column(BigInteger, nullable=False, default=0, comment="CSV 文件字节数")
    error_message = Column(String(1000), nullable=False, default="", comment="导出失败原因")
    started_at = Column(DateTime, nullable=True, comment="后台任务开始时间")
    finished_at = Column(DateTime, nullable=True, comment="后台任务完成时间")
    expires_at = Column(DateTime, nullable=True, comment="文件过期时间")
    created_by_name = Column(String(50), nullable=False, default="", comment="导出发起人")
