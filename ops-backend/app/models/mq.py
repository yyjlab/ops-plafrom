from sqlalchemy import BigInteger, Column, DateTime, Integer, String, Text

from app.db.session import Base
from app.models.base import AuditColumns


class MQPublishBatch(AuditColumns, Base):
    __tablename__ = "mq_publish_batch"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    exchange_name = Column(String(200), nullable=False, default="amq.default")
    routing_key = Column(String(500), nullable=False)
    headers_json = Column(Text, nullable=False, default="{}")
    payload_mode = Column(String(20), nullable=False, default="raw")
    message_template = Column(Text, nullable=False, default="")
    interval_milliseconds = Column(Integer, nullable=False, default=500)
    delivery_mode = Column(Integer, nullable=False, default=2)
    status = Column(String(20), nullable=False, default="queued", index=True)
    total_count = Column(Integer, nullable=False, default=0)
    success_count = Column(Integer, nullable=False, default=0)
    failure_count = Column(Integer, nullable=False, default=0)
    created_by = Column(BigInteger, nullable=True)
    created_name = Column(String(50), nullable=False, default="")
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)


class MQPublishItem(AuditColumns, Base):
    __tablename__ = "mq_publish_item"

    id = Column(BigInteger, primary_key=True, autoincrement=True)
    batch_id = Column(BigInteger, nullable=False, index=True)
    sequence = Column(Integer, nullable=False)
    payload_encrypted = Column(Text, nullable=False)
    payload_hash = Column(String(64), nullable=False)
    status = Column(String(20), nullable=False, default="queued", index=True)
    http_status = Column(Integer, nullable=True)
    routed = Column(Integer, nullable=True)
    response_message = Column(Text, nullable=False, default="")
    finished_at = Column(DateTime, nullable=True)
