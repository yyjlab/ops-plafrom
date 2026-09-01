from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.deps import get_db, require_system_admin
from app.core.timezone import format_datetime
from app.models.audit import OperationLog
from app.schemas.common import ApiResponse

router = APIRouter(prefix="/api/v1/system/operation-logs", tags=["系统管理 - 操作日志"])


@router.get("")
def list_operation_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=200),
    module: str = Query(""),
    username: str = Query(""),
    db: Session = Depends(get_db),
    _=Depends(require_system_admin),
):
    query = db.query(OperationLog)
    if module:
        query = query.filter(OperationLog.module == module)
    if username:
        query = query.filter(OperationLog.username.contains(username))
    total = query.count()
    records = query.order_by(OperationLog.id.desc()).offset((page - 1) * page_size).limit(page_size).all()
    return ApiResponse.ok(data={"total": total, "items": [{"id": item.id, "username": item.username, "module": item.module, "action": item.action, "method": item.method, "path": item.path, "client_ip": item.client_ip, "status_code": item.status_code, "detail": item.detail, "create_time": format_datetime(item.create_time)} for item in records]})
