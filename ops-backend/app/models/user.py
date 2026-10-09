from sqlalchemy import BigInteger, Column, ForeignKey, Integer, String, DateTime, Table, text
from sqlalchemy.orm import relationship

from app.db.session import Base
from app.models.base import AuditColumns


user_role = Table(
    "user_role",
    Base.metadata,
    Column("user_id", Integer, ForeignKey("user.id", ondelete="CASCADE"), primary_key=True),
    Column("role_id", Integer, ForeignKey("role.id", ondelete="CASCADE"), primary_key=True),
    Column("create_user", BigInteger, nullable=True, comment="创建人"),
    Column("create_time", DateTime, server_default=text("CURRENT_TIMESTAMP"), comment="创建时间"),
    Column("update_user", BigInteger, nullable=True, comment="更新人"),
    Column("update_time", DateTime, server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"), comment="更新时间"),
)


class User(AuditColumns, Base):
    __tablename__ = "user"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(50), unique=True, nullable=False)
    password = Column(String(255), nullable=False)
    real_name = Column(String(100), default="")
    dingtalk_union_id = Column(String(128), unique=True, nullable=True)
    is_disabled = Column(Integer, default=1)  # 1=启用, 0=禁用
    last_login_time = Column(DateTime, nullable=True)
    last_login_ip = Column(String(50), default="")

    roles = relationship("Role", secondary=user_role, back_populates="users", lazy="joined")


class Role(AuditColumns, Base):
    __tablename__ = "role"

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(50), unique=True, nullable=False)
    description = Column(String(255), default="")

    users = relationship("User", secondary=user_role, back_populates="roles", lazy="joined")
