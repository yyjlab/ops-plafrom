from contextlib import asynccontextmanager
import logging
import time
from ipaddress import ip_address

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api import applications, audit, auth, k8s, mq, resource, roles, slow_query, system_config, task, users
from app.core.config import settings
from app.core.security import decode_access_token
from app.db.init_db import init_db
from app.db.session import SessionLocal
from app.models.audit import OperationLog
from app.models.user import User
from app.services import audit_scheduler, resource_scheduler, slow_query_scheduler, task_service, workload_service
from app.services.mq_publish_service import recover_interrupted_batches
from app.services.slow_query_service import SlowQueryExportService

logger = logging.getLogger(__name__)


def _configure_app_logging() -> None:
    """Send application logs to the same terminal as Uvicorn."""
    app_logger = logging.getLogger("app")
    app_logger.setLevel(logging.INFO)
    if not app_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        app_logger.addHandler(handler)
    app_logger.propagate = False


_configure_app_logging()


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    recover_interrupted_batches()
    workload_service.recover_interrupted_operations()
    recovered_exports = SlowQueryExportService.recover_interrupted_runs()
    if recovered_exports:
        logger.warning("Marked %s interrupted slow-query export runs as failed", recovered_exports)
    task_service.start_scheduler()
    resource_scheduler.start_scheduler()
    slow_query_scheduler.start_scheduler()
    audit_scheduler.start_scheduler()
    yield
    task_service.stop_scheduler()
    resource_scheduler.stop_scheduler()
    slow_query_scheduler.stop_scheduler()
    audit_scheduler.stop_scheduler()


app = FastAPI(title="运维平台 API", version="3.0.0", docs_url="/docs" if settings.app_env == "dev" else None, redoc_url=None, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[item.strip() for item in settings.cors_origins.split(",") if item.strip()],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _module_for_path(path: str) -> str:
    if "/application-services" in path:
        return "应用"
    if "/containers" in path:
        return "容器"
    if "/resources" in path:
        return "资源"
    if "/tasks" in path:
        return "任务计划"
    if "/mq-publish" in path:
        return "应用工具"
    if "/database/" in path:
        return "数据库"
    if "/deployments" in path or "/applications" in path:
        return "应用发布"
    if "/system/" in path:
        return "系统管理"
    return "认证"


def _client_ip(request: Request) -> str:
    """Return the original client IP forwarded by the trusted frontend proxy."""
    forwarded_for = request.headers.get("X-Forwarded-For", "")
    for value in forwarded_for.split(","):
        candidate = value.strip()
        if not candidate:
            continue
        try:
            return str(ip_address(candidate))
        except ValueError:
            continue
    return request.client.host if request.client else ""


@app.middleware("http")
async def write_operation_log(request: Request, call_next):
    started_at = time.perf_counter()
    client_ip = _client_ip(request)
    try:
        response = await call_next(request)
    except Exception:
        logger.exception("API request failed: method=%s path=%s", request.method, request.url.path)
        raise
    if request.method == "OPTIONS" or not request.url.path.startswith("/api/v1/"):
        return response
    db = SessionLocal()
    audit_username = ""
    try:
        token = request.headers.get("X-Token", "")
        user_id = decode_access_token(token) if token else None
        user = db.query(User).filter(User.id == int(user_id)).first() if user_id else None
        audit_user_id = user.id if user else getattr(request.state, "audit_user_id", None)
        audit_username = user.username if user else getattr(request.state, "audit_username", "")
        db.add(OperationLog(
            user_id=audit_user_id,
            username=audit_username,
            module=_module_for_path(request.url.path),
            action=request.url.path.rsplit("/", 1)[-1] or request.method,
            method=request.method,
            path=request.url.path,
            client_ip=client_ip,
            status_code=response.status_code,
            detail="",
            create_user=audit_user_id,
            update_user=audit_user_id,
        ))
        db.commit()
    except Exception:
        db.rollback()
        # Audit availability must not prevent a user from completing the
        # original operation. The exception remains visible in backend logs.
        logger.exception("Failed to write operation log for %s %s", request.method, request.url.path)
    finally:
        db.close()
    logger.info(
        "API request completed: method=%s path=%s status=%s user=%s client_ip=%s duration_ms=%.1f",
        request.method,
        request.url.path,
        response.status_code,
        audit_username or "anonymous",
        client_ip,
        (time.perf_counter() - started_at) * 1000,
    )
    return response


@app.get("/health", tags=["健康检查"])
def health():
    return {"status": "ok", "service": "ops-platform"}


for router in [auth.router, users.router, roles.router, system_config.router, audit.router, k8s.router, resource.router, task.router, applications.router, mq.router, slow_query.router]:
    app.include_router(router)
