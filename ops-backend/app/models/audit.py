from sqlalchemy import Column, DateTime, Integer, String, Text

from app.db.session import Base
from app.models.base import AuditColumns


class OperationLog(AuditColumns, Base):
    """Append-only audit trail. The API intentionally exposes no update/delete action."""

    __tablename__ = "operation_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, nullable=True, index=True)
    username = Column(String(50), default="")
    module = Column(String(50), nullable=False, index=True)
    action = Column(String(100), nullable=False)
    method = Column(String(10), nullable=False)
    path = Column(String(255), nullable=False)
    client_ip = Column(String(64), default="")
    status_code = Column(Integer, nullable=False)
    detail = Column(Text, default="")
