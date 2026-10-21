from sqlalchemy import BigInteger, Column, DateTime, Integer, String, Text

from app.db.session import Base
from app.models.base import AuditColumns


class WorkloadOperation(AuditColumns, Base):
    """Persist one explicitly confirmed production Deployment operation."""

    __tablename__ = "workload_operation"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    operation_type = Column(String(20), nullable=False, comment="restart/scale/image")
    deployment_name = Column(String(253), nullable=False, index=True)
    namespace = Column(String(63), nullable=False, default="default")
    status = Column(String(20), nullable=False, default="queued", index=True)
    previous_replicas = Column(Integer, nullable=True)
    target_replicas = Column(Integer, nullable=True)
    expected_generation = Column(BigInteger, nullable=True)
    container_name = Column(String(253), nullable=False, default="")
    previous_image = Column(String(1000), nullable=False, default="")
    target_image = Column(String(1000), nullable=False, default="")
    reason = Column(String(500), nullable=False, default="")
    resource_version = Column(String(128), nullable=False, default="")
    deployment_uid = Column(String(128), nullable=False, default="")
    message = Column(Text, nullable=False, default="")
    created_by = Column(BigInteger, nullable=False)
    created_name = Column(String(50), nullable=False, default="")
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)
