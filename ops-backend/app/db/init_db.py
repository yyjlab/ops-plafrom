from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.db.session import Base, engine


def init_db() -> None:
    """Create only missing tables, then seed built-in data without altering existing schema."""
    from app import models  # noqa: F401
    from app.db.session import SessionLocal

    Base.metadata.create_all(bind=engine, checkfirst=True)
    db = SessionLocal()
    try:
        _seed_data(db)
    finally:
        db.close()


def _seed_data(db: Session) -> None:
    from app.models.user import Role, User
    from app.services.release_template_service import seed_release_service_templates

    default_roles = [
        ("system_admin", "系统管理员 - 拥有全部模块与操作权限"),
        ("normal_user", "普通用户 - 可查看容器与慢 SQL，并维护应用台账和慢 SQL 治理记录"),
    ]
    for name, desc in default_roles:
        role = db.query(Role).filter(Role.name == name).first()
        if not role:
            db.add(Role(name=name, description=desc))
        elif role.description != desc:
            role.description = desc
    db.commit()

    seed_release_service_templates(db)
    db.commit()

    from app.core.config import settings

    if (
        settings.initial_admin_username
        and settings.initial_admin_password
        and not db.query(User).filter(User.username == settings.initial_admin_username).first()
    ):
        admin_role = db.query(Role).filter(Role.name == "system_admin").first()
        admin = User(
            username=settings.initial_admin_username,
            password=hash_password(settings.initial_admin_password),
            real_name=settings.initial_admin_name,
            is_disabled=1,
            create_user=None,
            update_user=None,
        )
        if admin_role:
            admin.roles = [admin_role]
        db.add(admin)
        db.commit()
