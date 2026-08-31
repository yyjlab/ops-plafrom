from sqlalchemy import BigInteger, Column, DateTime, text


class AuditColumns:
    """Common persistence fields required by every platform-owned table."""

    create_user = Column(BigInteger, nullable=True, comment="创建人")
    create_time = Column(
        DateTime,
        nullable=True,
        server_default=text("CURRENT_TIMESTAMP"),
        comment="创建时间",
    )
    update_user = Column(BigInteger, nullable=True, comment="更新人")
    update_time = Column(
        DateTime,
        nullable=True,
        server_default=text("CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP"),
        comment="更新时间",
    )
