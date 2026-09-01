from sqlalchemy import Column, Integer, String, Text

from app.db.session import Base
from app.models.base import AuditColumns


class SystemConfig(AuditColumns, Base):
    """Database-backed settings managed by system administrators."""

    __tablename__ = "system_config"

    id = Column(Integer, primary_key=True, autoincrement=True)
    config_key = Column(String(100), nullable=False, unique=True)
    config_value = Column(Text, nullable=False, default="")
    is_secret = Column(Integer, nullable=False, default=0)
