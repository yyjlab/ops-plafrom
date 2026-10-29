from sqlalchemy import BigInteger, Column, DateTime, Integer, String, Text, UniqueConstraint

from app.db.session import Base
from app.models.base import AuditColumns


class Application(AuditColumns, Base):
    __tablename__ = "application"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False)
    description = Column(String(500), default="")
    project_name = Column(String(100), default="")
    project_owner = Column(String(100), default="")
    project_group = Column(String(100), default="")
    database_names = Column(String(1000), nullable=False, default="", comment="关联数据库，逗号分隔")
    repository_url = Column(String(500), default="")
    jenkins_url = Column(String(500), default="")
    is_deleted = Column(Integer, nullable=False, default=0, index=True)
    delete_user = Column(BigInteger, nullable=True, comment="删除人")
    delete_time = Column(DateTime, nullable=True, comment="删除时间")


class ReleaseServiceTemplate(AuditColumns, Base):
    """Selectable release service names maintained by platform administrators."""

    __tablename__ = "release_service_template"
    __table_args__ = (
        UniqueConstraint("release_type", "service_name", name="uk_release_service_template_type_name"),
    )

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    release_type = Column(String(20), nullable=False, index=True, comment="frontend/backend")
    service_name = Column(String(200), nullable=False)
    sort_order = Column(Integer, nullable=False, default=0, comment="模板内发布顺序")


class ReleaseBatch(AuditColumns, Base):
    """One pre-production Jenkins trigger request, containing many jobs."""

    __tablename__ = "release_batch"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    batch_no = Column(String(20), nullable=True, unique=True, comment="展示批次号，格式 yyyyMMddHH-序号")
    environment = Column(String(20), nullable=False, default="pre", index=True)
    release_type = Column(String(20), nullable=False, comment="frontend/backend")
    branch = Column(String(200), nullable=False, default="origin/master")
    interval_seconds = Column(Integer, nullable=False, default=20)
    source_content = Column(Text, nullable=False, default="")
    status = Column(String(20), nullable=False, default="queued", index=True, comment="queued/running/stopping/stopped/success/partial/failed")
    total_count = Column(Integer, nullable=False, default=0)
    success_count = Column(Integer, nullable=False, default=0)
    failure_count = Column(Integer, nullable=False, default=0)
    triggered_by = Column(BigInteger, nullable=True)
    triggered_name = Column(String(50), nullable=False, default="")
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)


class ReleaseItem(AuditColumns, Base):
    """A single Jenkins or Kubernetes deployment item within a release batch."""

    __tablename__ = "release_item"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    release_batch_id = Column(BigInteger, nullable=False, index=True)
    job_name = Column(String(200), nullable=False)
    sequence = Column(Integer, nullable=False)
    status = Column(String(20), nullable=False, default="queued", index=True, comment="queued/triggering/triggered/rolling/stopped/failed")
    http_status = Column(Integer, nullable=True)
    jenkins_queue_url = Column(String(1000), nullable=False, default="")
    jenkins_queue_id = Column(Integer, nullable=True)
    jenkins_build_number = Column(Integer, nullable=True)
    jenkins_build_url = Column(String(1000), nullable=False, default="")
    jenkins_result = Column(String(30), nullable=False, default="")
    jenkins_building = Column(Integer, nullable=False, default=0)
    response_message = Column(Text, nullable=False, default="")
    triggered_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
    deploy_mode = Column(String(20), nullable=False, default="jenkins", comment="jenkins/k8s")
    frontend_publish_mode = Column(String(20), nullable=False, default="", comment="生产前端：legacy/preprod/build；空为历史记录")
    namespace = Column(String(100), nullable=False, default="")
    container_name = Column(String(200), nullable=False, default="")
    previous_image = Column(String(1000), nullable=False, default="")
    target_image = Column(String(1000), nullable=False, default="")
    rollout_status = Column(String(30), nullable=False, default="")


class ReleaseLog(AuditColumns, Base):
    __tablename__ = "release_log"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    release_batch_id = Column(BigInteger, nullable=False, index=True)
    release_item_id = Column(BigInteger, nullable=True, index=True)
    level = Column(String(20), nullable=False, default="INFO")
    message = Column(Text, nullable=False)
