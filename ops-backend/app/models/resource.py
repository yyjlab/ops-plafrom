from sqlalchemy import BigInteger, Column, DateTime, Float, Integer, String, Text, UniqueConstraint

from app.db.session import Base
from app.models.base import AuditColumns


class CloudServer(AuditColumns, Base):
    """Huawei Cloud ECS inventory stored in the platform database."""

    __tablename__ = "cloud_server"
    __table_args__ = (UniqueConstraint("provider", "instance_id", name="uk_cloud_server_provider_instance"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    provider = Column(String(30), nullable=False, default="huawei", comment="云厂商")
    instance_id = Column(String(100), nullable=False, comment="云主机实例 ID")
    name = Column(String(150), nullable=False, default="", comment="云主机名称")
    region = Column(String(80), default="", comment="区域")
    project_id = Column(String(100), default="", comment="项目 ID")
    status = Column(String(30), default="", comment="实例状态")
    flavor = Column(String(120), default="", comment="规格")
    private_ip = Column(String(100), default="", comment="私网 IP")
    public_ip = Column(String(100), default="", comment="公网 IP")
    vcpu = Column(Integer, default=0, comment="CPU 核数")
    memory_gb = Column(Float, default=0, comment="内存 GB")
    os_type = Column(String(120), default="", comment="操作系统")
    source_data = Column(Text, default="", comment="华为云原始响应")
    last_sync_time = Column(DateTime, nullable=True, comment="最后同步时间")
    last_seen_at = Column(DateTime, nullable=True, comment="最近一次完整同步发现时间")
    sync_batch_id = Column(String(36), default="", comment="最近同步批次")
    is_active = Column(Integer, nullable=False, default=1, index=True, comment="是否在当前同步范围：1是 0否")


class CloudServerMetric(AuditColumns, Base):
    __tablename__ = "cloud_server_metric"
    __table_args__ = (UniqueConstraint("server_id", name="uk_cloud_server_metric_server"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    server_id = Column(BigInteger, nullable=False, comment="云主机主键")
    sample_time = Column(DateTime, nullable=False, index=True, comment="采样时间")
    cpu_usage_avg = Column(Float, default=0, comment="平均 CPU 利用率")
    memory_usage_avg = Column(Float, default=0, comment="平均内存利用率")
    cpu_sample_count = Column(Integer, nullable=False, default=0, comment="CPU 有效样本数")
    memory_sample_count = Column(Integer, nullable=False, default=0, comment="内存有效样本数")
    data_status = Column(String(20), nullable=False, default="incomplete", comment="complete/incomplete")


class IdleServerDiscovery(AuditColumns, Base):
    __tablename__ = "idle_server_discovery"
    __table_args__ = (UniqueConstraint("server_id", name="uk_idle_server_discovery_server"),)

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    server_id = Column(BigInteger, nullable=False, index=True, comment="云主机主键")
    cpu_usage_avg = Column(Float, default=0, comment="平均 CPU 利用率")
    memory_usage_avg = Column(Float, default=0, comment="平均内存利用率")
    status = Column(String(20), nullable=False, default="pending", index=True, comment="pending/confirmed/resolved/incomplete")
    detected_time = Column(DateTime, nullable=False, comment="发现时间")
    handled_user = Column(BigInteger, nullable=True, comment="处置人")
    handled_time = Column(DateTime, nullable=True, comment="处置时间")
    confirm_expire_time = Column(DateTime, nullable=True, comment="确认有效期截止时间")
    trigger_criteria = Column(String(20), nullable=False, default="", comment="cpu/memory/cpu,memory")
    remark = Column(String(500), default="", comment="处置备注")
